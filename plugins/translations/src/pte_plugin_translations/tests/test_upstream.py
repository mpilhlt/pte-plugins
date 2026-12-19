"""
Unit tests of the upstream proposals of the translation plugin: the three-way merge, the files and the
pull request route, against a fake GitHub.

@testCovers plugins/translations/src/pte_plugin_translations/upstream.py
@testCovers plugins/translations/src/pte_plugin_translations/routes.py
"""

import json
from typing import Any
from unittest.mock import patch

from fastapi_app.plugin_api import PullRequestResult

from pte_plugin_translations import catalogs, routes, upstream, workspace
from pte_plugin_translations.tests.test_translations import ENGLISH, GERMAN, TestRoutes, TranslationsTestCase

PATH = "plugins/sample/src/pte_plugin_sample/locales"


def upstream_files(german: dict[str, Any] | None = None, status: dict[str, Any] | None = None, english: dict[str, Any] | None = None) -> dict[str, str | None]:
    """The files of the fake upstream repository, the German catalog with 1-space indentation."""
    return {
        f"{PATH}/en.json": json.dumps(english or ENGLISH, indent=2),
        f"{PATH}/de.json": json.dumps(german if german is not None else GERMAN, ensure_ascii=False, indent=1) + "\n",
        f"{PATH}/status/de.json": json.dumps(status or {"keys": {"title": {"state": "reviewed", "source": "Trash"}}}),
    }


class FakeUpstream:
    """Patches the GitHub reads of the upstream module."""

    def __init__(self, files: dict[str, str | None]):
        self.files = files

    def __enter__(self) -> "FakeUpstream":
        self.patches = [
            patch.object(upstream, "read_github_file", side_effect=lambda token, repo, ref, path: self.files.get(path)),
            patch.object(upstream, "github_branch_head", return_value="sha1"),
            patch.object(upstream, "github_default_branch", return_value="main"),
        ]
        for p in self.patches:
            p.start()
        return self

    def __exit__(self, *args: object) -> None:
        for p in self.patches:
            p.stop()


class TestMerge(TranslationsTestCase):

    def edit(self, key: str, text: str, state: str = "reviewed") -> None:
        workspace.update_entries("de", "plugin.sample", lambda e: e.update({key: workspace.make_entry(text, state, catalogs.english_reference(key, catalogs.flatten(ENGLISH)) or "", "manual", "anna")}))  # type: ignore[arg-type]

    def build(self, files: dict[str, str | None], choices: dict[str, Any] | None = None) -> upstream.RepositoryProposal:
        with FakeUpstream(files):
            return upstream.build_proposal("tok", "mpilhlt/pte-plugins", [self.view()], "de", choices or {})

    def test_change_only_here_is_taken_with_upstream_indentation(self) -> None:
        self.edit("by", "Gelöscht von {{user}}")
        proposal = self.build(upstream_files())
        self.assertEqual(proposal.branch, "main")
        [file] = proposal.files
        self.assertEqual((file.added, file.changed, file.conflicts), (1, 0, []))
        catalog = json.loads(file.catalog)
        self.assertEqual(list(catalog), ["title", "confirm", "by"])
        self.assertTrue(file.catalog.startswith('{\n "title"'))
        status = json.loads(file.status)["keys"]
        self.assertEqual(status["by"], {"state": "reviewed", "source": "Deleted by {{user}}"})
        self.assertEqual([f.path for f in proposal.changed_files()], [f"{PATH}/de.json", f"{PATH}/status/de.json"])

    def test_both_changed_is_a_conflict_until_chosen(self) -> None:
        self.edit("title", "Abfall")
        files = upstream_files({**GERMAN, "title": "Mülleimer"})
        self.assertEqual([c.key for c in self.build(files).files[0].conflicts], ["title"])
        ours = self.build(files, {"plugin.sample": {"title": "ours"}}).files[0]
        self.assertEqual(json.loads(ours.catalog)["title"], "Abfall")
        theirs = self.build(files, {"plugin.sample": {"title": "theirs"}}).files[0]
        self.assertEqual(json.loads(theirs.catalog)["title"], "Mülleimer")

    def test_same_change_upstream_is_no_conflict(self) -> None:
        self.edit("title", "Abfall")
        proposal = self.build(upstream_files({**GERMAN, "title": "Abfall"}))
        self.assertEqual(proposal.files[0].conflicts, [])

    def test_keys_gone_upstream_are_dropped(self) -> None:
        self.edit("by", "Gelöscht von {{user}}")
        english = {key: value for key, value in ENGLISH.items() if key != "by"}
        file = self.build(upstream_files(english=english)).files[0]
        self.assertEqual(file.dropped, ["by"])
        self.assertNotIn("by", json.loads(file.catalog))

    def test_new_language_title_and_branch(self) -> None:
        workspace.update_entries("fr", "plugin.sample", lambda e: e.update(title=workspace.make_entry("Corbeille", "draft", "Trash", "model", "anna", "fake/m")))
        with FakeUpstream({f"{PATH}/en.json": json.dumps(ENGLISH)}):
            proposal = upstream.build_proposal("tok", "mpilhlt/pte-plugins", [catalogs.load_view(self.source, "fr")], "fr", {})
        title, body = upstream.default_text(proposal, "fr", "French", "anna")
        self.assertEqual(title, "feat(sample): add French translation (draft)")
        self.assertIn("fake/m", body)
        self.assertTrue(body.endswith(upstream.FOOTER))
        self.assertEqual(upstream.branch_name("pt-BR", "Anna Maria"), "pdf-tei-editor/i18n-pt-br-anna-maria")

    def test_detect_indent(self) -> None:
        self.assertEqual(upstream.detect_indent('{\n    "a": 1\n}'), 4)
        self.assertEqual(upstream.detect_indent(None), 2)


class TestProposalRoutes(TestRoutes):

    def test_open_requires_token_then_opens(self) -> None:
        catalogs.save_message(self.view(), "by", "Gelöscht von {{user}}", None, "reviewed", "anna")
        body = {"locale": "de", "repository": "mpilhlt/pte-plugins"}
        with FakeUpstream(upstream_files()), patch.object(routes, "require_user_secret", side_effect=routes.MissingSecretError("github")):
            self.assertEqual(self.client.post("/api/plugins/translations/proposal", json=body).status_code, 428)
            response = self.client.get("/api/plugins/translations/proposal", params={"locale": "de", "language": "German"})
        self.assertEqual(response.status_code, 200, response.text)
        preview = response.json()
        self.assertFalse(preview["has_token"])
        self.assertEqual([repo["repository"] for repo in preview["repositories"]], ["mpilhlt/pte-plugins"])
        opened: dict[str, Any] = {}

        def fake_open(token: str, repo: str, base: str, files: list[Any], title: str, text: str, branch: str, **kwargs: Any) -> PullRequestResult:
            opened.update(token=token, repo=repo, base=base, paths=[f.path for f in files], title=title, branch=branch, update=kwargs["update_existing"])
            kwargs["check_base"]("sha1")
            return PullRequestResult(url="https://github.com/mpilhlt/pte-plugins/pull/5", number=5, branch=branch, fork=None)

        with FakeUpstream(upstream_files()), patch.object(routes, "require_user_secret", return_value="tok"), patch.object(routes, "open_github_pull_request", side_effect=fake_open):
            response = self.client.post("/api/plugins/translations/proposal", json={**body, "language": "German"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(opened["title"], "fix(sample): update the German translation")
        self.assertEqual((opened["branch"], opened["update"]), ("pdf-tei-editor/i18n-de-anna", True))
        self.assertEqual(upstream.read_proposals()[0]["number"], 5)
        with patch.object(routes, "require_user_secret", return_value="tok"), patch.object(routes, "github_pull_request_state", return_value="merged"):
            self.assertEqual(self.client.get("/api/plugins/translations/proposals").json()["proposals"][0]["state"], "merged")
