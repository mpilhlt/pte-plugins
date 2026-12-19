"""
The catalogs as the translation plugin sees them: the shipped catalog of a source with the workspace
over it ("effective" messages), the rows of the editor, the summaries of the overview, publishing on
the instance, the ZIP export, the import and the absorption of messages that a release brought.
"""

import io
import json
import zipfile
from dataclasses import dataclass, field
from typing import Literal

from fastapi_app.plugin_api import (
    CatalogSource,
    StatusEntry,
    check_message,
    delete_instance_catalog,
    key_state,
    list_instance_namespaces,
    plural_category,
    plural_keys,
    read_instance_catalog,
    serialize_status,
    shipped_catalog,
    shipped_status,
    write_instance_catalog,
)

from .workspace import Entry, make_entry, read_entries, update_entries

ENGLISH = "en"
DisplayState = Literal["missing", "draft", "reviewed", "outdated"]
_RANK: dict[str, int] = {"reviewed": 0, "draft": 1, "outdated": 2, "missing": 3}


def base_key(key: str) -> str:
    """The key without its plural suffix."""
    category = plural_category(key)
    return key[: -len(category) - 1] if category else key


def is_plural(key: str, english: dict[str, str]) -> bool:
    """
    Whether a key is a form of a plural message: it has a plural suffix and English has both the
    ``_one`` and the ``_other`` form. A key such as ``variant_other`` ("Other") without a ``_one``
    form in English is a plain message.
    """
    if not plural_category(key):
        return False
    base = base_key(key)
    return f"{base}_one" in english and f"{base}_other" in english


def english_reference(key: str, english: dict[str, str]) -> str | None:
    """The English message of a key, or of its ``_other`` form for a plural form English lacks."""
    if key in english:
        return english[key]
    return english.get(f"{base_key(key)}_other") if is_plural(key, english) else None


@dataclass
class CatalogView:
    """The shipped catalog of a source and locale with the workspace over it."""

    source: CatalogSource
    locale: str
    english: dict[str, str]
    shipped: dict[str, str]
    shipped_status: dict[str, StatusEntry]
    workspace: dict[str, Entry]
    published: dict[str, str] = field(default_factory=dict)

    @property
    def effective(self) -> dict[str, str]:
        """The messages: the workspace over the shipped catalog."""
        messages = dict(self.shipped)
        messages.update({key: entry["text"] for key, entry in self.workspace.items()})
        return messages

    @property
    def effective_status(self) -> dict[str, StatusEntry]:
        """The status entries: the workspace's over the shipped ones."""
        status = dict(self.shipped_status)
        status.update({key: StatusEntry(state=entry["state"], source=entry["source"]) for key, entry in self.workspace.items()})
        return status

    def state(self, key: str) -> DisplayState:
        """The state of a key with the workspace applied."""
        return key_state(key, self.effective, self.english, self.effective_status)

    def shipped_state(self, key: str) -> DisplayState:
        """The state of a key in the shipped catalog."""
        return key_state(key, self.shipped, self.english, self.shipped_status)


def load_view(source: CatalogSource, locale: str) -> CatalogView:
    """The view of a source and locale."""
    prefix = f"{source.namespace}:"
    published = {key[len(prefix):]: value for key, value in read_instance_catalog(locale, source.namespace).items()}
    return CatalogView(
        source=source,
        locale=locale,
        english=shipped_catalog(source, ENGLISH),
        shipped=shipped_catalog(source, locale),
        shipped_status=shipped_status(source, locale),
        workspace=read_entries(locale, source.namespace),
        published=published,
    )


def groups(english: dict[str, str], categories: list[str]) -> list[tuple[str, list[str]]]:
    """
    The message groups of a catalog in English order: ``(base key, keys)``, one key for a plain
    message, the keys of the locale's plural categories for a plural message (``is_plural()``).
    Keys with a plural suffix whose English catalog lacks the ``_one`` or ``_other`` form are plain messages.
    """
    result: list[tuple[str, list[str]]] = []
    seen: set[str] = set()
    for key in english:
        base = base_key(key)
        if base in seen:
            continue
        seen.add(base)
        if is_plural(key, english):
            result.append((base, plural_keys(key, categories or ["one", "other"])))
        elif plural_category(key):
            # suffixes without "_one" and "_other" forms in English are separate messages, not plural forms
            seen.discard(base)
            result.append((key, [key]))
        else:
            result.append((base, [key]))
    return result


def _worst(states: list[DisplayState]) -> DisplayState:
    return max(states, key=lambda state: _RANK[state])


def form_row(view: CatalogView, key: str) -> dict[str, object]:
    """One message of the editor: English, text, states, workspace and published values."""
    effective = view.effective
    text = effective.get(key)
    entry = view.workspace.get(key)
    published = view.published.get(key)
    category = plural_category(key)
    return {
        "key": key,
        "category": category,
        "english": english_reference(key, view.english) or "",
        "text": text,
        "state": view.state(key),
        "shipped": view.shipped.get(key),
        "shipped_state": view.shipped_state(key),
        "changed": entry is not None,
        "origin": entry["origin"] if entry else None,
        "model": entry.get("model") if entry else None,
        "updated_by": entry["updated_by"] if entry else None,
        "updated_at": entry["updated_at"] if entry else None,
        "old_english": (entry or view.shipped_status.get(key) or {}).get("source") if view.state(key) == "outdated" else None,
        "published": published,
        "unpublished_change": entry is not None and published != text and text != view.shipped.get(key),
        "problems": check_message(key, text, view.english) if text is not None else [],
    }


def rows(view: CatalogView, categories: list[str]) -> list[dict[str, object]]:
    """The rows of the editor: one per message group, with its forms."""
    result: list[dict[str, object]] = []
    for base, keys in groups(view.english, categories):
        forms = [form_row(view, key) for key in keys]
        result.append({
            "key": base,
            "plural": keys[0] != base,
            "state": _worst([form["state"] for form in forms]),  # type: ignore[misc]
            "changed": any(form["changed"] for form in forms),
            "forms": forms,
        })
    return result


def summary(view: CatalogView) -> dict[str, int]:
    """Counts of the message groups of a view by state, and the workspace and instance counts."""
    counts = {"messages": 0, "reviewed": 0, "draft": 0, "outdated": 0, "missing": 0}
    for _base, keys in groups(view.english, []):
        present = [key for key in keys if key in view.effective] or keys
        state = _worst([view.state(key) for key in present])
        counts["messages"] += 1
        counts[state] += 1
    counts["translated"] = counts["messages"] - counts["missing"]
    counts["workspace"] = len(view.workspace)
    counts["published"] = len(view.published)
    return counts


# --- changes ---------------------------------------------------------------------------------------


class EditConflict(Exception):
    """The message changed since the client loaded it."""

    def __init__(self, current: str | None):
        super().__init__("conflict")
        self.current = current


class InvalidMessage(ValueError):
    """A message that does not pass the catalog checks."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def _absorbed(view: CatalogView, key: str, entry: Entry) -> bool:
    """Whether an entry says nothing the shipped catalog does not say already."""
    if view.shipped.get(key) != entry["text"]:
        return False
    shipped = view.shipped_status.get(key)
    return shipped is not None and shipped["state"] == entry["state"] and shipped["source"] == entry["source"]


def check_key(view: CatalogView, key: str) -> str:
    """The English reference of a key; ValueError for a key the English catalog does not have."""
    reference = english_reference(key, view.english)
    if reference is None:
        raise InvalidMessage([f'"{key}" has no English message'])
    return reference


def save_message(view: CatalogView, key: str, text: str, base: str | None, state: str, user: str) -> None:
    """
    Store a translator's message in the workspace.

    Args:
        view: The view the message belongs to
        key: The key
        text: The new message
        base: The message the client started from (None: there was none), for the conflict check
        state: ``reviewed`` or ``draft``
        user: The user name

    Raises:
        InvalidMessage: if the message fails the checks
        EditConflict: if the message changed since the client loaded it
    """
    reference = check_key(view, key)
    problems = check_message(key, text, view.english)
    if problems:
        raise InvalidMessage(problems)
    key_state_value: Literal["draft", "reviewed"] = "draft" if state == "draft" else "reviewed"

    def change(entries: dict[str, Entry]) -> None:
        current = entries[key]["text"] if key in entries else view.shipped.get(key)
        if current != base and current != text:
            raise EditConflict(current)
        entry = make_entry(text, key_state_value, reference, "manual", user)
        if _absorbed(view, key, entry):
            entries.pop(key, None)
        else:
            entries[key] = entry

    view.workspace = update_entries(view.locale, view.source.namespace, change)


def set_state(view: CatalogView, keys: list[str], state: str, user: str) -> int:
    """Mark messages reviewed or draft; returns how many were changed. Keys without a message are skipped."""
    key_state_value: Literal["draft", "reviewed"] = "draft" if state == "draft" else "reviewed"
    changed = 0

    def change(entries: dict[str, Entry]) -> None:
        nonlocal changed
        for key in keys:
            reference = english_reference(key, view.english)
            text = entries[key]["text"] if key in entries else view.shipped.get(key)
            if reference is None or text is None:
                continue
            previous = entries.get(key)
            entry = make_entry(text, key_state_value, reference, previous["origin"] if previous else "manual", user, previous.get("model") if previous else None)
            if _absorbed(view, key, entry):
                entries.pop(key, None)
            else:
                entries[key] = entry
            changed += 1

    view.workspace = update_entries(view.locale, view.source.namespace, change)
    return changed


def revert(view: CatalogView, keys: list[str]) -> int:
    """Remove messages from the workspace, so that the shipped ones apply again."""
    removed = 0

    def change(entries: dict[str, Entry]) -> None:
        nonlocal removed
        for key in keys:
            if entries.pop(key, None) is not None:
                removed += 1

    view.workspace = update_entries(view.locale, view.source.namespace, change)
    return removed


def flatten(catalog: object, prefix: str = "") -> dict[str, str]:
    """A nested i18next catalog as dotted keys; values that are not strings are skipped."""
    flat: dict[str, str] = {}
    if not isinstance(catalog, dict):
        return flat
    for key, value in catalog.items():
        path = f"{prefix}{key}"
        if isinstance(value, str):
            flat[path] = value
        elif isinstance(value, dict):
            flat.update(flatten(value, path + "."))
    return flat


def import_catalog(view: CatalogView, catalog: object, user: str) -> dict[str, object]:
    """
    Import an i18next JSON catalog for the view's source and locale: its valid messages that differ
    from the effective ones become drafts.

    Returns:
        ``{"imported": int, "unchanged": int, "skipped": [problem, ...]}``
    """
    messages = flatten(catalog)
    skipped: list[str] = []
    accepted: dict[str, tuple[str, str]] = {}
    effective = view.effective
    unchanged = 0
    for key, text in messages.items():
        reference = english_reference(key, view.english)
        problems = check_message(key, text, view.english) if reference is not None else [f'"{key}" has no English message']
        if problems:
            skipped.extend(problems)
        elif effective.get(key) == text:
            unchanged += 1
        else:
            accepted[key] = (text, reference or "")

    def change(entries: dict[str, Entry]) -> None:
        for key, (text, reference) in accepted.items():
            entries[key] = make_entry(text, "draft", reference, "import", user)

    if accepted:
        view.workspace = update_entries(view.locale, view.source.namespace, change)
    return {"imported": len(accepted), "unchanged": unchanged, "skipped": skipped}


# --- publishing ------------------------------------------------------------------------------------


def ordered(view: CatalogView, messages: dict[str, str]) -> dict[str, str]:
    """Messages in the order of the English catalog (plural forms English lacks after their group)."""
    order: dict[str, int] = {}
    for index, key in enumerate(view.english):
        order.setdefault(key, index)
        order.setdefault(base_key(key), index)
    return dict(sorted(messages.items(), key=lambda item: (order.get(item[0], order.get(base_key(item[0]), len(order))), item[0])))


def publish(view: CatalogView) -> int:
    """Write the messages of the view that differ from the shipped ones to the instance layer; returns their number."""
    messages = {key: text for key, text in view.effective.items() if view.shipped.get(key) != text and english_reference(key, view.english) is not None}
    write_instance_catalog(view.source.namespace, view.locale, ordered(view, messages))
    return len(messages)


def unpublish(locale: str) -> int:
    """Remove all instance catalogs of a locale; returns their number."""
    removed = 0
    for namespace in list_instance_namespaces(locale):
        if delete_instance_catalog(namespace, locale):
            removed += 1
    return removed


def absorb(view: CatalogView) -> tuple[int, int]:
    """
    Remove what a release made redundant: workspace entries equal to the shipped message and state,
    and instance messages equal to the shipped message.

    Returns:
        ``(workspace entries removed, instance messages removed)``
    """
    redundant = [key for key, entry in view.workspace.items() if _absorbed(view, key, entry)]
    removed_workspace = revert(view, redundant) if redundant else 0
    stale = [key for key, text in view.published.items() if view.shipped.get(key) == text]
    if stale:
        remaining = {key: text for key, text in view.published.items() if key not in stale}
        write_instance_catalog(view.source.namespace, view.locale, remaining)
        view.published = remaining
    return removed_workspace, len(stale)


# --- export ----------------------------------------------------------------------------------------


def nest(messages: dict[str, str]) -> dict[str, object]:
    """Dotted keys as a nested catalog."""
    nested: dict[str, object] = {}
    for key, text in messages.items():
        node = nested
        parts = key.split(".")
        for part in parts[:-1]:
            child = node.setdefault(part, {})
            if not isinstance(child, dict):
                break
            node = child
        else:
            node[parts[-1]] = text
    return nested


def catalog_files(view: CatalogView) -> tuple[str, str]:
    """The catalog file and the status file of the view, as they belong in the repository."""
    messages = ordered(view, {key: text for key, text in view.effective.items() if english_reference(key, view.english) is not None})
    catalog = json.dumps(nest(messages), ensure_ascii=False, indent=2) + "\n"
    status_entries = view.effective_status
    status = serialize_status({key: status_entries[key] for key in messages if key in status_entries})
    return catalog, status


def export_directory(source: CatalogSource) -> str:
    """The directory of a source in the ZIP: ``<owner>/<repo>/<path>``, or ``local/<namespace>`` without upstream."""
    if source.repository and source.path:
        return f"{source.repository}/{source.path}"
    return f"local/{source.namespace}"


def export_zip(views: list[CatalogView]) -> bytes:
    """A ZIP with the catalog and status files of the views in repository layout."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for view in views:
            catalog, status = catalog_files(view)
            directory = export_directory(view.source)
            archive.writestr(f"{directory}/{view.locale}.json", catalog)
            archive.writestr(f"{directory}/status/{view.locale}.json", status)
    return buffer.getvalue()
