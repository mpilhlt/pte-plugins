"""
Upstream proposals: the workspace changes of a locale as one pull request per repository (#1261, phase 4).

For each changed catalog, the catalog and status files are read at the head of the target branch and
merged per key, three ways: base = the shipped catalog of this instance, ours = the workspace over it,
theirs = upstream. A key only the workspace changed takes the workspace value; a key that both changed
differently is a conflict the user resolves ("ours" or "theirs"). Keys the upstream English catalog no
longer has are dropped. The files are written in the order of the upstream English catalog, with the
indentation of the upstream file, so the diff contains only the changed messages.
"""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from fastapi_app.config import get_settings
from fastapi_app.lib.utils.config_utils import get_config
from fastapi_app.plugin_api import (
    ChangedFile,
    StatusEntry,
    github_branch_head,
    github_default_branch,
    parse_status,
    plural_category,
    read_github_file,
    serialize_status,
)

from .catalogs import CatalogView, base_key, english_reference, flatten, nest
from .workspace import read_glossary

CORE_REPOSITORY = "mpilhlt/pdf-tei-editor"
DEFAULT_TARGET_BRANCHES = {CORE_REPOSITORY: "devel"}
FOOTER = "Proposed with the PDF-TEI Editor translation plugin."
Choice = Literal["ours", "theirs"]


@dataclass
class Conflict:
    """A key that the workspace and upstream changed differently."""

    key: str
    base: str | None
    ours: str
    theirs: str | None


@dataclass
class FileProposal:
    """The merged files of one catalog."""

    namespace: str
    label: str
    plugin_id: str | None
    path: str
    new_file: bool
    catalog: str
    status: str
    changed_catalog: bool
    changed_status: bool
    locale: str = ""
    added: int = 0
    changed: int = 0
    missing: int = 0
    drafts: int = 0
    dropped: list[str] = field(default_factory=list)
    conflicts: list[Conflict] = field(default_factory=list)
    models: set[str] = field(default_factory=set)
    reviewers: set[str] = field(default_factory=set)


@dataclass
class RepositoryProposal:
    """The proposal for one repository."""

    repository: str
    branch: str
    base_sha: str
    files: list[FileProposal]
    title: str = ""
    body: str = ""
    extra_files: list[ChangedFile] = field(default_factory=list)

    @property
    def conflicts(self) -> int:
        return sum(len(f.conflicts) for f in self.files)

    def changed_files(self) -> list[ChangedFile]:
        """The files that differ from upstream."""
        result: list[ChangedFile] = []
        for f in self.files:
            if f.changed_catalog:
                result.append(ChangedFile(f"{f.path}/{f.locale}.json", f.catalog))
            if f.changed_status:
                result.append(ChangedFile(f"{f.path}/status/{f.locale}.json", f.status))
        return result + self.extra_files


def target_branch(token: str | None, repository: str) -> str:
    """The branch proposals of a repository go to: ``plugin.translations.target-branch.<owner/repo>``, a default, or the default branch."""
    configured = get_config().get(f"plugin.translations.target-branch.{repository}", default=None)
    if isinstance(configured, str) and configured:
        return configured
    return DEFAULT_TARGET_BRANCHES.get(repository) or github_default_branch(token, repository)


def detect_indent(text: str | None) -> int:
    """The indentation of a JSON file (spaces of its first indented line), 2 by default."""
    for line in (text or "").splitlines()[1:]:
        stripped = line.lstrip(" ")
        if stripped and len(stripped) < len(line):
            return len(line) - len(stripped)
    return 2


def _parse_json(text: str | None) -> object:
    if not text:
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {}


def _order(english: dict[str, str], messages: dict[str, str]) -> dict[str, str]:
    order: dict[str, int] = {}
    for index, key in enumerate(english):
        order.setdefault(key, index)
        order.setdefault(base_key(key), index)
    return dict(sorted(messages.items(), key=lambda item: (order.get(item[0], order.get(base_key(item[0]), len(order))), item[0])))


def merge_view(view: CatalogView, upstream_english: dict[str, str], upstream_catalog: dict[str, str], upstream_status: dict[str, StatusEntry], choices: dict[str, Choice]) -> tuple[dict[str, str], dict[str, StatusEntry], FileProposal]:
    """
    Merge the workspace of a view into the upstream catalog and status file.

    Returns:
        The merged messages, the merged status entries and the proposal's counts and conflicts
        (catalog, status and path are filled in by the caller)
    """
    proposal = FileProposal(namespace=view.source.namespace, label=view.source.label, plugin_id=view.source.plugin_id, path=view.source.path or "", new_file=not upstream_catalog, catalog="", status="", changed_catalog=False, changed_status=False)
    messages = dict(upstream_catalog)
    status = dict(upstream_status)
    for key, entry in view.workspace.items():
        reference = english_reference(key, upstream_english)
        if reference is None:
            proposal.dropped.append(key)
            continue
        base = view.shipped.get(key)
        theirs = upstream_catalog.get(key)
        ours = entry["text"]
        take_ours = theirs == base or theirs == ours
        if not take_ours:
            choice = choices.get(key)
            if choice is None:
                proposal.conflicts.append(Conflict(key=key, base=base, ours=ours, theirs=theirs))
                continue
            take_ours = choice == "ours"
        if not take_ours:
            continue
        if theirs is None:
            proposal.added += 1
        elif theirs != ours:
            proposal.changed += 1
        messages[key] = ours
        status[key] = StatusEntry(state=entry["state"], source=entry["source"])
        if entry.get("model"):
            proposal.models.add(str(entry["model"]))
        if entry["state"] == "reviewed":
            proposal.reviewers.add(entry["updated_by"])
    messages = _order(upstream_english, {key: text for key, text in messages.items() if english_reference(key, upstream_english) is not None})
    status = {key: status[key] for key in messages if key in status}
    groups = {base_key(key) if plural_category(key) and f"{base_key(key)}_other" in upstream_english else key for key in upstream_english}
    translated = {base_key(key) if plural_category(key) and f"{base_key(key)}_other" in upstream_english else key for key in messages}
    proposal.missing = len(groups - translated)
    proposal.drafts = sum(1 for key in messages if status.get(key, {"state": "draft"})["state"] == "draft")
    return messages, status, proposal


def _read_all(token: str | None, repository: str, sha: str, paths: list[str]) -> dict[str, str | None]:
    with ThreadPoolExecutor(max_workers=8) as pool:
        texts = list(pool.map(lambda path: read_github_file(token, repository, sha, path), paths))
    return dict(zip(paths, texts))


def build_proposal(token: str | None, repository: str, views: list[CatalogView], locale: str, choices: dict[str, dict[str, Choice]]) -> RepositoryProposal:
    """
    The merged files of the views of one repository against the head of its target branch.

    Args:
        choices: Resolutions of conflicts by namespace and key
    """
    branch = target_branch(token, repository)
    sha = github_branch_head(token, repository, branch)
    paths: list[str] = []
    for view in views:
        base = view.source.path or ""
        paths += [f"{base}/en.json", f"{base}/{locale}.json", f"{base}/status/{locale}.json"]
    texts = _read_all(token, repository, sha, paths)
    files: list[FileProposal] = []
    for view in views:
        base = view.source.path or ""
        english = flatten(_parse_json(texts[f"{base}/en.json"]))
        catalog_text = texts[f"{base}/{locale}.json"]
        status_text = texts[f"{base}/status/{locale}.json"]
        upstream_catalog = flatten(_parse_json(catalog_text))
        try:
            upstream_status = parse_status(_parse_json(status_text), f"{base}/status/{locale}.json") if status_text else {}
        except ValueError:
            upstream_status = {}
        messages, status, proposal = merge_view(view, english, upstream_catalog, upstream_status, choices.get(view.source.namespace, {}))
        indent = detect_indent(catalog_text) if catalog_text else detect_indent(texts[f"{base}/en.json"])
        proposal.catalog = json.dumps(nest(messages), ensure_ascii=False, indent=indent) + "\n"
        proposal.status = serialize_status(status)
        proposal.changed_catalog = bool(messages) and proposal.catalog != catalog_text
        proposal.changed_status = bool(status) and proposal.status != status_text
        proposal.locale = locale
        if proposal.changed_catalog or proposal.changed_status or proposal.conflicts or proposal.dropped:
            files.append(proposal)
    result = RepositoryProposal(repository=repository, branch=branch, base_sha=sha, files=files)
    if repository == CORE_REPOSITORY:
        glossary = glossary_file(locale)
        if glossary is not None and glossary.text != read_github_file(token, repository, sha, glossary.path):
            result.extra_files.append(glossary)
    return result


def glossary_file(locale: str) -> ChangedFile | None:
    """The glossary of a locale as ``docs/i18n/<locale>/glossary.json`` of the core repository."""
    text = read_glossary(locale)
    terms: list[dict[str, str]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        source, _, target = line.partition("=")
        terms.append({"term": source.strip(), "translation": (target or source).strip()})
    if not terms:
        return None
    return ChangedFile(f"docs/i18n/{locale}/glossary.json", json.dumps({"terms": terms}, ensure_ascii=False, indent=2) + "\n")


def default_text(proposal: RepositoryProposal, locale: str, language: str, username: str) -> tuple[str, str]:
    """The default title and body (also the commit message) of a proposal."""
    new_language = all(f.new_file for f in proposal.files)
    drafts = sum(f.drafts for f in proposal.files)
    plugin_ids = sorted({f.plugin_id for f in proposal.files if f.plugin_id})
    scope = ",".join(plugin_ids) if proposal.repository != CORE_REPOSITORY and plugin_ids and len(plugin_ids) == len(proposal.files) else "i18n"
    if new_language:
        title = f"feat({scope}): add {language} translation" + (" (draft)" if drafts else "")
    else:
        title = f"fix({scope}): update the {language} translation"
    lines = [f"{language} ({locale}), proposed by {username}.", "", "| Catalog | Added | Changed | Drafts | Still missing |", "| --- | --- | --- | --- | --- |"]
    for f in proposal.files:
        lines.append(f"| {f.label} (`{f.namespace}`) | {f.added} | {f.changed} | {f.drafts} | {f.missing} |")
    models = sorted({m for f in proposal.files for m in f.models})
    reviewers = sorted({r for f in proposal.files for r in f.reviewers})
    lines.append("")
    if drafts:
        lines.append(f"{drafts} messages are drafts that no person has reviewed yet" + (f" (written by {', '.join(models)})." if models else "."))
    if reviewers:
        lines.append(f"Reviewed by: {', '.join(reviewers)}.")
    dropped = [f"{f.namespace}: {key}" for f in proposal.files for key in f.dropped]
    if dropped:
        lines.append(f"Left out, the English catalog upstream no longer has them: {', '.join(dropped[:20])}" + (" …" if len(dropped) > 20 else ""))
    lines += ["", FOOTER]
    return title, "\n".join(lines)


def branch_name(locale: str, username: str) -> str:
    """``pdf-tei-editor/i18n-<locale>-<user>``: one branch per locale and user, updated by later proposals."""
    slug = re.sub(r"[^a-z0-9-]+", "-", username.lower()).strip("-") or "user"
    return f"pdf-tei-editor/i18n-{locale.lower()}-{slug}"


# --- tracking --------------------------------------------------------------------------------------


def _proposals_path() -> Path:
    return get_settings().plugins_data_dir / "translations" / "proposals.json"


def read_proposals() -> list[dict[str, object]]:
    """The recorded proposals, newest first."""
    path = _proposals_path()
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return [p for p in data if isinstance(p, dict)] if isinstance(data, list) else []


def record_proposal(repository: str, locale: str, username: str, number: int, url: str, branch: str) -> None:
    """Record a pull request (an update of a recorded one only refreshes its time)."""
    proposals = [p for p in read_proposals() if not (p.get("repository") == repository and p.get("number") == number)]
    proposals.insert(0, {"repository": repository, "locale": locale, "user": username, "number": number, "url": url, "branch": branch, "updated_at": datetime.now(UTC).isoformat(timespec="seconds")})
    path = _proposals_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(proposals[:200], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


