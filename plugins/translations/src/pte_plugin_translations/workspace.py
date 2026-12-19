"""
The workspace of the translation plugin: edits and drafts of this instance, per locale and namespace.

Each catalog is a JSON file ``<plugins data dir>/translations/workspace/<locale>/<namespace>.json``:

.. code-block:: json

    {"entries": {"confirm.empty": {"text": "...", "state": "reviewed", "source": "<English>",
                                   "origin": "manual", "updated_by": "anna", "updated_at": "2026-12-19T10:00:00+00:00"}}}

``source`` is the English message the text was made from; ``origin`` is ``manual``, ``model`` or
``import``. Nothing in the workspace is visible to users until it is published on the instance.

Writes take an exclusive file lock per locale, so that the uvicorn workers do not overwrite each
other's changes, and replace the file atomically.
"""

import fcntl
import json
import os
import re
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, NotRequired, TypedDict, cast

from fastapi_app.config import get_settings

Origin = Literal["manual", "model", "import"]
KeyState = Literal["draft", "reviewed"]

_LOCALE = re.compile(r"[a-z]{2,3}(-[A-Za-z0-9]{2,8})*")
_NAMESPACE = re.compile(r"[a-z0-9][a-z0-9._-]*")


class Entry(TypedDict):
    """A message of the workspace."""

    text: str
    state: KeyState
    source: str
    origin: Origin
    updated_by: str
    updated_at: str
    model: NotRequired[str]


class WorkspaceError(ValueError):
    """An invalid locale or namespace."""


def workspace_dir() -> Path:
    """The root directory of the workspace."""
    return get_settings().plugins_data_dir / "translations" / "workspace"


def _check(locale: str, namespace: str | None = None) -> None:
    if not _LOCALE.fullmatch(locale) or locale == "en":
        raise WorkspaceError(f'"{locale}" is not a locale the workspace can hold')
    if namespace is not None and (not _NAMESPACE.fullmatch(namespace) or ".." in namespace):
        raise WorkspaceError(f'"{namespace}" is not a namespace')


def _path(locale: str, namespace: str) -> Path:
    _check(locale, namespace)
    return workspace_dir() / locale / f"{namespace}.json"


def now() -> str:
    """The current time in ISO 8601, UTC."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def read_entries(locale: str, namespace: str) -> dict[str, Entry]:
    """The entries of a namespace and locale, by dotted key; empty if there are none."""
    path = _path(locale, namespace)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries, dict):
        return {}
    return {key: cast(Entry, entry) for key, entry in entries.items() if isinstance(entry, dict) and isinstance(entry.get("text"), str)}


def list_locales() -> list[str]:
    """The locales that have workspace catalogs."""
    root = workspace_dir()
    if not root.is_dir():
        return []
    return sorted(p.name for p in root.iterdir() if p.is_dir() and _LOCALE.fullmatch(p.name) and any(p.glob("*.json")))


def list_namespaces(locale: str) -> list[str]:
    """The namespaces that have workspace entries in a locale."""
    _check(locale)
    directory = workspace_dir() / locale
    if not directory.is_dir():
        return []
    return sorted(p.stem for p in directory.glob("*.json") if read_entries(locale, p.stem))


@contextmanager
def _locked(locale: str) -> Iterator[None]:
    directory = workspace_dir() / locale
    directory.mkdir(parents=True, exist_ok=True)
    with open(directory / ".lock", "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _write(locale: str, namespace: str, entries: dict[str, Entry]) -> None:
    path = _path(locale, namespace)
    if not entries:
        path.unlink(missing_ok=True)
        return
    text = json.dumps({"entries": entries}, ensure_ascii=False, indent=1) + "\n"
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def update_entries(locale: str, namespace: str, change: Callable[[dict[str, Entry]], None]) -> dict[str, Entry]:
    """
    Change the entries of a namespace and locale under the lock of the locale.

    Args:
        locale: The locale
        namespace: The namespace
        change: Changes the entries in place; may raise to abort without writing

    Returns:
        The entries after the change
    """
    _check(locale, namespace)
    with _locked(locale):
        entries = read_entries(locale, namespace)
        change(entries)
        _write(locale, namespace, entries)
        return entries


def make_entry(text: str, state: KeyState, source: str, origin: Origin, user: str, model: str | None = None) -> Entry:
    """A new entry, stamped with the user and the current time."""
    entry = Entry(text=text, state=state, source=source, origin=origin, updated_by=user, updated_at=now())
    if model:
        entry["model"] = model
    return entry


def delete_locale(locale: str) -> None:
    """Remove all workspace catalogs of a locale."""
    _check(locale)
    with _locked(locale):
        for path in (workspace_dir() / locale).glob("*.json"):
            path.unlink(missing_ok=True)


def glossary_path(locale: str) -> Path:
    """The glossary of a locale (text, one term per line)."""
    _check(locale)
    return get_settings().plugins_data_dir / "translations" / "glossary" / f"{locale}.txt"


def read_glossary(locale: str) -> str:
    """The glossary of a locale, empty if there is none."""
    path = glossary_path(locale)
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def write_glossary(locale: str, text: str) -> None:
    """Store the glossary of a locale; an empty text deletes it."""
    path = glossary_path(locale)
    if not text.strip():
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.strip() + "\n", encoding="utf-8")
