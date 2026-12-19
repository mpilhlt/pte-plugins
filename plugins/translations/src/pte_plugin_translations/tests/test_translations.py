"""
Unit tests of the translation plugin: workspace, catalog views, publishing, export, import, the draft
job and the routes.

@testCovers plugins/translations/src/pte_plugin_translations/workspace.py
@testCovers plugins/translations/src/pte_plugin_translations/catalogs.py
@testCovers plugins/translations/src/pte_plugin_translations/drafting.py
@testCovers plugins/translations/src/pte_plugin_translations/routes.py
@testCovers plugins/translations/src/pte_plugin_translations/plugin.py
"""

import asyncio
import io
import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from fastapi_app.config import get_settings
from fastapi_app.plugin_api import CatalogSource, read_instance_catalog

from pte_plugin_translations import catalogs, drafting, routes, workspace
from pte_plugin_translations.plugin import TranslationsPlugin

ENGLISH = {
    "title": "Trash",
    "confirm": {"empty": "Delete all {{count}} files?"},
    "emptied_one": "{{count}} file deleted",
    "emptied_other": "{{count}} files deleted",
    "by": "Deleted by {{user}}",
    "done_one": "Collection {{name}} deleted",
    "done_many": "{{count}} collections deleted",
}
GERMAN = {
    "title": "Papierkorb",
    "confirm": {"empty": "Alle {{count}} Dateien löschen?"},
}
GERMAN_STATUS = {"keys": {"title": {"state": "reviewed", "source": "Trash"}, "confirm.empty": {"state": "reviewed", "source": "Delete all {{count}} files?"}}}


class TranslationsTestCase(unittest.TestCase):
    """A plugin source with English and German catalogs in a temporary directory, and an empty workspace."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="translations-test-"))
        locales = self.tmp / "locales"
        (locales / "status").mkdir(parents=True)
        (locales / "en.json").write_text(json.dumps(ENGLISH), encoding="utf-8")
        (locales / "de.json").write_text(json.dumps(GERMAN), encoding="utf-8")
        (locales / "status" / "de.json").write_text(json.dumps(GERMAN_STATUS), encoding="utf-8")
        self.source = CatalogSource(namespace="plugin.sample", origin="plugin", label="Sample", plugin_id="sample", repository="mpilhlt/pte-plugins", path="plugins/sample/src/pte_plugin_sample/locales", directory=locales)
        self._clean()

    def tearDown(self) -> None:
        self._clean()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _clean(self) -> None:
        shutil.rmtree(get_settings().plugins_data_dir / "translations", ignore_errors=True)
        shutil.rmtree(get_settings().data_root / "locales", ignore_errors=True)

    def view(self, locale: str = "de") -> catalogs.CatalogView:
        return catalogs.load_view(self.source, locale)


class TestCatalogs(TranslationsTestCase):

    def test_rows_expand_plural_forms_of_the_locale(self) -> None:
        rows: list[Any] = catalogs.rows(self.view("pl"), ["one", "few", "many", "other"])
        plural = next(row for row in rows if row["key"] == "emptied")
        self.assertEqual([form["key"] for form in plural["forms"]], ["emptied_one", "emptied_few", "emptied_many", "emptied_other"])
        self.assertEqual(plural["forms"][1]["english"], "{{count}} files deleted")
        self.assertEqual(plural["state"], "missing")

    def test_summary_counts_groups(self) -> None:
        summary = catalogs.summary(self.view())
        self.assertEqual(summary["messages"], 6)
        self.assertEqual(summary["reviewed"], 2)
        self.assertEqual(summary["missing"], 4)

    def test_suffixes_without_other_form_are_plain_messages(self) -> None:
        rows: list[Any] = catalogs.rows(self.view("pl"), ["one", "few", "many", "other"])
        done = [row for row in rows if row["key"].startswith("done")]
        self.assertEqual([(row["key"], row["plural"], [form["key"] for form in row["forms"]]) for row in done], [("done_one", False, ["done_one"]), ("done_many", False, ["done_many"])])

    def test_other_suffix_without_one_form_is_a_plain_message(self) -> None:
        english = {"variant_other": "Other", "file_one": "{{count}} file", "file_other": "{{count}} files"}
        self.assertEqual(catalogs.groups(english, ["one", "many", "other"]), [("variant_other", ["variant_other"]), ("file", ["file_one", "file_many", "file_other"])])
        self.assertIsNone(catalogs.english_reference("variant_one", english))
        self.assertEqual(catalogs.english_reference("file_many", english), "{{count}} files")

    def test_save_validates_and_detects_conflicts(self) -> None:
        view = self.view()
        with self.assertRaises(catalogs.InvalidMessage):
            catalogs.save_message(view, "by", "Gelöscht von {{name}}", None, "reviewed", "anna")
        catalogs.save_message(view, "by", "Gelöscht von {{user}}", None, "reviewed", "anna")
        entry = workspace.read_entries("de", "plugin.sample")["by"]
        self.assertEqual((entry["text"], entry["state"], entry["source"], entry["updated_by"]), ("Gelöscht von {{user}}", "reviewed", "Deleted by {{user}}", "anna"))
        with self.assertRaises(catalogs.EditConflict) as raised:
            catalogs.save_message(self.view(), "by", "Von {{user}} gelöscht", None, "reviewed", "ben")
        self.assertEqual(raised.exception.current, "Gelöscht von {{user}}")
        catalogs.save_message(self.view(), "by", "Von {{user}} gelöscht", "Gelöscht von {{user}}", "reviewed", "ben")
        self.assertEqual(self.view().state("by"), "reviewed")

    def test_unknown_key_is_refused(self) -> None:
        with self.assertRaises(catalogs.InvalidMessage):
            catalogs.save_message(self.view(), "nope", "x", None, "reviewed", "anna")

    def test_saving_the_shipped_message_leaves_no_entry(self) -> None:
        catalogs.save_message(self.view(), "title", "Abfall", "Papierkorb", "reviewed", "anna")
        catalogs.save_message(self.view(), "title", "Papierkorb", "Abfall", "reviewed", "anna")
        self.assertEqual(workspace.read_entries("de", "plugin.sample"), {})

    def test_set_state_and_revert(self) -> None:
        self.assertEqual(catalogs.set_state(self.view(), ["title", "by"], "draft", "anna"), 1)
        self.assertEqual(self.view().state("title"), "draft")
        self.assertEqual(catalogs.revert(self.view(), ["title"]), 1)
        self.assertEqual(self.view().state("title"), "reviewed")

    def test_outdated_entry(self) -> None:
        workspace.update_entries("de", "plugin.sample", lambda entries: entries.update(by=workspace.make_entry("Gelöscht von {{user}}", "reviewed", "Removed by {{user}}", "manual", "anna")))
        row = catalogs.form_row(self.view(), "by")
        self.assertEqual(row["state"], "outdated")
        self.assertEqual(row["old_english"], "Removed by {{user}}")

    def test_publish_writes_changed_messages_only(self) -> None:
        catalogs.save_message(self.view(), "by", "Gelöscht von {{user}}", None, "draft", "anna")
        self.assertEqual(catalogs.publish(self.view()), 1)
        self.assertEqual(read_instance_catalog("de", "plugin.sample"), {"plugin.sample:by": "Gelöscht von {{user}}"})
        self.assertFalse(catalogs.form_row(self.view(), "by")["unpublished_change"])
        self.assertEqual(catalogs.unpublish("de"), 1)
        self.assertEqual(read_instance_catalog("de", "plugin.sample"), {})

    def test_absorb_removes_shipped_messages(self) -> None:
        workspace.update_entries("de", "plugin.sample", lambda entries: entries.update(title=workspace.make_entry("Papierkorb", "reviewed", "Trash", "manual", "anna")))
        catalogs.save_message(self.view(), "by", "Gelöscht von {{user}}", None, "reviewed", "anna")
        catalogs.publish(self.view())
        (self.tmp / "locales" / "de.json").write_text(json.dumps({**GERMAN, "by": "Gelöscht von {{user}}"}), encoding="utf-8")
        status = json.loads(json.dumps(GERMAN_STATUS))
        status["keys"]["by"] = {"state": "reviewed", "source": "Deleted by {{user}}"}
        (self.tmp / "locales" / "status" / "de.json").write_text(json.dumps(status), encoding="utf-8")
        self.assertEqual(catalogs.absorb(self.view()), (2, 1))
        self.assertEqual(workspace.read_entries("de", "plugin.sample"), {})
        self.assertEqual(read_instance_catalog("de", "plugin.sample"), {})

    def test_export_zip_in_repository_layout(self) -> None:
        catalogs.save_message(self.view(), "by", "Gelöscht von {{user}}", None, "reviewed", "anna")
        with zipfile.ZipFile(io.BytesIO(catalogs.export_zip([self.view()]))) as archive:
            directory = "mpilhlt/pte-plugins/plugins/sample/src/pte_plugin_sample/locales"
            self.assertEqual(sorted(archive.namelist()), [f"{directory}/de.json", f"{directory}/status/de.json"])
            catalog = json.loads(archive.read(f"{directory}/de.json"))
            self.assertEqual(list(catalog), ["title", "confirm", "by"])
            status = json.loads(archive.read(f"{directory}/status/de.json"))
            self.assertEqual(status["keys"]["by"], {"state": "reviewed", "source": "Deleted by {{user}}"})

    def test_import_creates_drafts(self) -> None:
        result: Any = catalogs.import_catalog(self.view(), {"title": "Papierkorb", "by": "Von {{user}}", "emptied_one": "{{count}} Datei", "bad": "x", "confirm": {"empty": "Löschen?"}}, "anna")
        self.assertEqual((result["imported"], result["unchanged"], len(result["skipped"])), (3, 1, 1))
        self.assertEqual(self.view().state("by"), "draft")


class FakeProvider:
    """An LLM provider that answers from a function of the prompt."""

    id = "fake"
    label = "Fake"

    def __init__(self, answer: Any):
        self.answer = answer
        self.prompts: list[str] = []

    async def chat_completion(self, model_id: str, system_prompt: str, user_prompt: str) -> str:
        self.prompts.append(user_prompt)
        return self.answer(user_prompt)


class FakeContext:
    """The parts of a JobContext the draft handler uses."""

    def __init__(self) -> None:
        self.job = SimpleNamespace(id="job1", owner="anna")
        self.steps: dict[str, object] = {}
        self.reports: list[dict[str, object]] = []

    def has_step(self, key: str) -> bool:
        return key in self.steps

    async def save_step(self, key: str, result: object = None) -> None:
        self.steps[key] = result

    async def report(self, **fields: object) -> None:
        self.reports.append(fields)


def french_answer(prompt: str) -> str:
    items = json.loads(prompt.split("Items:\n", 1)[1].split("\n\nYour previous answer", 1)[0])
    answer = []
    for item in items:
        if "forms" in item:
            answer.append({"key": item["key"], "forms": {form: "{{count}} fichier(s) supprimé(s)" for form in item["forms"]}})
        elif item["key"] == "by":
            answer.append({"key": "by", "text": "Supprimé par {{utilisateur}}"})  # wrong placeholder
        else:
            answer.append({"key": item["key"], "text": "FR " + item["english"]})
    return json.dumps(answer)


class TestDrafting(TranslationsTestCase):

    def run_job(self, provider: FakeProvider, **params: Any) -> dict[str, object]:
        draft_params = drafting.DraftParams(locale="fr", language="French", plural_categories=["one", "many", "other"], **params)
        with patch.object(drafting, "resolve_inference_model", return_value=(provider, "m1")), patch.object(drafting, "job_user", return_value={"username": "anna"}):
            return asyncio.run(drafting.run_draft(FakeContext(), draft_params, [self.source]))  # type: ignore[arg-type]

    def test_batches_respect_limits(self) -> None:
        items = [drafting.Item(key=f"k{i}", forms=[f"k{i}"], english={f"k{i}": "word " * 100}) for i in range(70)]
        self.assertEqual([len(batch) for batch in drafting.batches(items)], [30, 30, 10])

    def test_draft_stores_valid_answers_as_drafts(self) -> None:
        provider = FakeProvider(french_answer)
        result = self.run_job(provider)
        self.assertEqual(result["stored"], 7)  # title, confirm.empty, emptied_one/_many/_other, done_one, done_many; "by" stays invalid
        self.assertEqual(len(result["failed"]), 1)  # type: ignore[arg-type]
        entries = workspace.read_entries("fr", "plugin.sample")
        self.assertEqual(entries["title"]["text"], "FR Trash")
        self.assertEqual((entries["title"]["state"], entries["title"]["origin"], entries["title"]["model"]), ("draft", "model", "fake/m1"))
        self.assertNotIn("by", entries)
        self.assertEqual(len(provider.prompts), 3)  # the call for "by" alone and its retry with feedback

    def test_draft_keeps_messages_of_people(self) -> None:
        workspace.update_entries("fr", "plugin.sample", lambda entries: entries.update(title=workspace.make_entry("Corbeille", "reviewed", "Trash", "manual", "ben")))
        self.run_job(FakeProvider(french_answer))
        self.assertEqual(workspace.read_entries("fr", "plugin.sample")["title"]["text"], "Corbeille")
        self.run_job(FakeProvider(french_answer), mode="selected", keys={"plugin.sample": ["title"]})
        self.assertEqual(workspace.read_entries("fr", "plugin.sample")["title"]["text"], "FR Trash")

    def test_provider_failure_splits_batch(self) -> None:
        def answer(prompt: str) -> str:
            if prompt.count('"key"') > 1:
                raise drafting.LLMProviderError("too long")
            return french_answer(prompt)

        result = self.run_job(FakeProvider(answer))
        self.assertEqual(result["stored"], 7)


class TestRoutes(TranslationsTestCase):

    def setUp(self) -> None:
        super().setUp()
        from fastapi_app.lib.core.dependencies import require_authenticated_user

        self.user: dict[str, Any] = {"username": "anna", "roles": ["translator"]}
        app = FastAPI()
        app.include_router(routes.router)
        app.dependency_overrides[require_authenticated_user] = lambda: self.user
        app.dependency_overrides[routes.get_sources] = lambda: [self.source]
        self.client = TestClient(app)

    def test_roles(self) -> None:
        self.assertEqual(TranslationsPlugin().metadata["required_roles"], ["translator", "admin"])
        self.user = {"username": "carl", "roles": ["user", "reviewer"]}
        self.assertEqual(self.client.get("/api/plugins/translations/overview").status_code, 403)

    def test_overview_and_catalog(self) -> None:
        data = self.client.get("/api/plugins/translations/overview").json()
        self.assertIn("de", data["locales"])
        self.assertFalse(data["is_admin"])
        self.assertEqual(data["sources"][0]["locales"]["de"]["reviewed"], 2)
        rows = self.client.get("/api/plugins/translations/catalog", params={"namespace": "plugin.sample", "locale": "de"}).json()["rows"]
        self.assertEqual([row["key"] for row in rows], ["title", "confirm.empty", "emptied", "by", "done_one", "done_many"])
        self.assertEqual(self.client.get("/api/plugins/translations/catalog", params={"namespace": "x", "locale": "de"}).status_code, 404)

    def test_edit_conflict_and_publish_permission(self) -> None:
        url = "/api/plugins/translations/message"
        body = {"namespace": "plugin.sample", "locale": "de", "key": "title", "text": "Abfall", "base": "Papierkorb"}
        self.assertEqual(self.client.put(url, json=body).json()["text"], "Abfall")
        response = self.client.put(url, json={**body, "text": "Mülleimer"})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["detail"]["params"]["current"], "Abfall")
        self.assertEqual(self.client.put(url, json={**body, "key": "by", "text": "{{name}}", "base": None}).status_code, 400)
        self.assertEqual(self.client.post("/api/plugins/translations/publish", json={"locale": "de"}).status_code, 403)
        self.user = {"username": "root", "roles": ["admin"]}
        self.assertEqual(self.client.post("/api/plugins/translations/publish", json={"locale": "de"}).json(), {"messages": 1, "namespaces": 1})

    def test_export_without_changes(self) -> None:
        self.assertEqual(self.client.get("/api/plugins/translations/export", params={"locale": "de"}).status_code, 404)
        response = self.client.get("/api/plugins/translations/export", params={"locale": "de", "scope": "all"})
        self.assertEqual(response.headers["content-type"], "application/zip")


if __name__ == "__main__":
    unittest.main()
