"""
Drafts written by a language model: the job ``translations.draft``.

The job selects the message groups to draft (missing, outdated, or chosen keys) per source, sends them
in batches to the model, validates every answer like a manual edit and stores the valid messages in
the workspace as drafts. Messages a translator wrote or reviewed in the workspace are never replaced,
except for keys the user selected.
"""

import hashlib
import json
import logging
from dataclasses import dataclass, field
from typing import Literal

from fastapi_jobqueue import JobContext
from pydantic import BaseModel, Field

from fastapi_app.lib.jobs import job_type, job_user
from fastapi_app.plugin_api import (
    CatalogSource,
    LLMProvider,
    LLMProviderError,
    UnusableResponseError,
    check_message,
    complete_with_retry,
    extract_json_list,
    inference_context,
    plural_category,
    resolve_inference_model,
)

from .catalogs import CatalogView, english_reference, groups, load_view
from .workspace import Entry, make_entry, read_glossary, update_entries

logger = logging.getLogger(__name__)

DRAFT_JOB_TYPE = "translations.draft"
LOG_PREFIX = "translations"
MAX_BATCH_ITEMS = 60
MAX_BATCH_WORDS = 3000

Mode = Literal["missing", "outdated", "selected"]


class DraftParams(BaseModel):
    """Parameters of a draft job."""

    locale: str
    language: str = Field(description="The English name of the language, e.g. 'French'")
    namespaces: list[str] | None = None
    mode: Mode = "missing"
    keys: dict[str, list[str]] = Field(default_factory=dict, description="Selected base keys by namespace (mode 'selected')")
    plural_categories: list[str] = Field(default_factory=lambda: ["one", "other"])
    formality: Literal["formal", "informal", "none"] = "none"
    notes: str = ""
    reference_locale: str | None = None
    provider_id: str | None = None
    model_id: str | None = None


@dataclass
class Item:
    """A message group to draft."""

    key: str
    forms: list[str]
    english: dict[str, str]
    reference: dict[str, str] = field(default_factory=dict)

    @property
    def words(self) -> int:
        return sum(len(text.split()) for text in self.english.values())


def select_items(view: CatalogView, mode: Mode, selected: list[str], categories: list[str], reference: CatalogView | None = None) -> list[Item]:
    """The message groups of a view the job drafts."""
    chosen = set(selected)
    items: list[Item] = []
    for base, keys in groups(view.english, categories):
        if mode == "selected":
            if base not in chosen:
                continue
        else:
            states = [view.state(key) for key in keys]
            if mode == "missing" and "missing" not in states:
                continue
            if mode == "outdated" and "outdated" not in states:
                continue
        english = {key: english_reference(key, view.english) or "" for key in keys}
        ref = {key: reference.effective[key] for key in keys if reference and key in reference.effective}
        items.append(Item(key=base, forms=keys, english=english, reference=ref))
    return items


def batches(items: list[Item]) -> list[list[Item]]:
    """Items in batches of at most MAX_BATCH_ITEMS items and about MAX_BATCH_WORDS English words."""
    result: list[list[Item]] = []
    current: list[Item] = []
    words = 0
    for item in items:
        if current and (len(current) >= MAX_BATCH_ITEMS or words + item.words > MAX_BATCH_WORDS):
            result.append(current)
            current, words = [], 0
        current.append(item)
        words += item.words
    if current:
        result.append(current)
    return result


def system_prompt(params: DraftParams, glossary: str) -> str:
    """The instructions for the model."""
    formality = {
        "formal": "Address the user formally (e.g. 'Sie' in German, 'vous' in French).",
        "informal": "Address the user informally (e.g. 'du' in German, 'tu' in French).",
        "none": "Use the form of address that is usual for software interfaces in this language.",
    }[params.formality]
    parts = [
        f"You translate the user interface of the PDF-TEI Editor, a web application in which researchers annotate PDF documents and their TEI XML encoding (extraction with GROBID, review of annotations, language-model assistance), from English into {params.language} ({params.locale}).",
        "Rules:",
        "- Keep every placeholder in double curly braces, e.g. {{count}} or {{name}}, exactly as written; do not translate the name inside the braces.",
        "- Do not translate product names, file formats, XML element names or keyboard keys (TEI, GROBID, PDF, XML, Ctrl, Enter).",
        "- Keep sentence case, punctuation and the length roughly as in English; labels stay short.",
        "- Each item has a key (its place in the interface) and the English text; neighbouring keys of an item belong to the same part of the interface.",
        "- An item with 'forms' is a plural message: give one text for each plural category listed, in the grammar of the target language.",
        f"- {formality}",
    ]
    if glossary.strip():
        parts += ["Glossary (use these translations, or keep the term where it says so):", glossary.strip()]
    if params.notes.strip():
        parts += ["Notes from the translator:", params.notes.strip()]
    parts.append('Answer with a JSON array only: [{"key": "...", "text": "..."}] for a plain item, [{"key": "...", "forms": {"one": "...", "other": "..."}}] for a plural item.')
    return "\n".join(parts)


def user_prompt(namespace: str, items: list[Item], reference_locale: str | None) -> str:
    """The items of a batch for the model."""
    payload: list[dict[str, object]] = []
    for item in items:
        entry: dict[str, object] = {"key": item.key}
        if item.forms == [item.key]:
            entry["english"] = item.english[item.forms[0]]
            if item.reference:
                entry[f"reference_{reference_locale}"] = item.reference.get(item.forms[0])
        else:
            entry["english"] = {plural_category(key): text for key, text in item.english.items()}
            entry["forms"] = [plural_category(key) for key in item.forms]
            if item.reference:
                entry[f"reference_{reference_locale}"] = {plural_category(key): text for key, text in item.reference.items()}
        payload.append(entry)
    return f"Namespace: {namespace}\nItems:\n{json.dumps(payload, ensure_ascii=False, indent=1)}"


def parse_answer(raw: str, items: list[Item], english: dict[str, str]) -> tuple[list[tuple[str, str]], list[str]]:
    """
    The valid messages of an answer as ``(key, text)`` and the problems of the invalid ones.

    Raises:
        UnusableResponseError: if the answer has no JSON array
    """
    by_key = {item.key: item for item in items}
    kept: list[tuple[str, str]] = []
    dropped: list[str] = []
    for obj in extract_json_list(raw, LOG_PREFIX):
        if not isinstance(obj, dict):
            continue
        item = by_key.get(str(obj.get("key", "")))
        if item is None:
            dropped.append(f'unknown key "{obj.get("key")}"')
            continue
        texts: dict[str, str] = {}
        if isinstance(obj.get("text"), str) and len(item.forms) == 1:
            texts[item.forms[0]] = obj["text"]
        elif isinstance(obj.get("forms"), dict):
            for key in item.forms:
                value = obj["forms"].get(plural_category(key))
                if isinstance(value, str):
                    texts[key] = value
        missing = [key for key in item.forms if key not in texts]
        if missing:
            dropped.append(f'"{item.key}" lacks {", ".join(missing)}')
            continue
        problems = [problem for key, text in texts.items() for problem in check_message(key, text, english)]
        if problems:
            dropped.extend(problems)
            continue
        kept.extend(texts.items())
    return kept, dropped


def retry_note(dropped: list[str]) -> str:
    """Feedback for the second call when every message of the first answer was invalid."""
    return "\n\nYour previous answer could not be used: " + "; ".join(dropped[:20]) + ". Answer again with a valid JSON array and keep all placeholders."


async def draft_batch(provider: LLMProvider, model_id: str, system: str, view: CatalogView, items: list[Item], reference_locale: str | None) -> tuple[list[tuple[str, str]], list[str]]:
    """
    Draft one batch: one call, then one more call for the items that came back invalid or missing,
    split in halves when the provider fails.

    Returns:
        The valid messages and the problems of the items that stayed without a draft
    """
    try:
        kept, dropped = await complete_with_retry(provider, model_id, system, user_prompt(view.source.namespace, items, reference_locale), lambda raw: parse_answer(raw, items, view.english), retry_note, LOG_PREFIX)
    except (LLMProviderError, UnusableResponseError, TimeoutError) as error:
        if len(items) > 1:
            middle = len(items) // 2
            first = await draft_batch(provider, model_id, system, view, items[:middle], reference_locale)
            second = await draft_batch(provider, model_id, system, view, items[middle:], reference_locale)
            return first[0] + second[0], first[1] + second[1]
        return [], [f'"{items[0].key}": {error}']
    item_of = {form: item.key for item in items for form in item.forms}
    done = {item_of[key] for key, _ in kept if key in item_of}
    rest = [item for item in items if item.key not in done]
    if rest and len(rest) < len(items):
        try:
            more, dropped = await complete_with_retry(provider, model_id, system, user_prompt(view.source.namespace, rest, reference_locale), lambda raw: parse_answer(raw, rest, view.english), retry_note, LOG_PREFIX)
            kept += more
        except (LLMProviderError, UnusableResponseError, TimeoutError) as error:
            dropped = [str(error)]
        done |= {item_of[key] for key, _ in kept if key in item_of}
    failed = [item.key for item in items if item.key not in done]
    return kept, ([f"{', '.join(failed)}: {'; '.join(dropped[:5]) or 'no answer'}"] if failed else [])


def store_drafts(view: CatalogView, messages: list[tuple[str, str]], mode: Mode, user: str, model: str) -> int:
    """Store drafted messages in the workspace; returns how many were stored."""
    stored = 0

    def change(entries: dict[str, Entry]) -> None:
        nonlocal stored
        for key, text in messages:
            existing = entries.get(key)
            if mode != "selected":
                if existing is not None and existing["origin"] != "model" and view.state(key) != "outdated":
                    continue
                if mode == "missing" and (existing is not None or key in view.shipped):
                    continue
            entries[key] = make_entry(text, "draft", english_reference(key, view.english) or "", "model", user, model)
            stored += 1

    view.workspace = update_entries(view.locale, view.source.namespace, change)
    return stored


def batch_step(namespace: str, items: list[Item]) -> str:
    """The step key of a batch, from its keys, so that a resumed job skips the batches it stored."""
    digest = hashlib.sha256("\n".join(item.key for item in items).encode()).hexdigest()[:16]
    return f"batch:{namespace}:{digest}"


async def run_draft(ctx: JobContext, params: DraftParams, sources: list[CatalogSource]) -> dict[str, object]:
    """Draft the messages of the job's sources; the job handler with the sources passed in (for tests)."""
    user = job_user(ctx.job)
    provider, model_id = resolve_inference_model({"provider_id": params.provider_id, "model_id": params.model_id, "username": user["username"]})
    model_label = f"{provider.id}/{model_id}"
    system = system_prompt(params, read_glossary(params.locale))
    chosen = [s for s in sources if params.namespaces is None or s.namespace in params.namespaces]
    plan: list[tuple[CatalogView, list[Item]]] = []
    for source in chosen:
        view = load_view(source, params.locale)
        reference = load_view(source, params.reference_locale) if params.reference_locale else None
        items = select_items(view, params.mode, params.keys.get(source.namespace, []), params.plural_categories, reference)
        if items:
            plan.append((view, items))
    total = sum(len(items) for _, items in plan)
    done = stored = 0
    failed: list[str] = []
    with inference_context(feature="translations"):
        for view, items in plan:
            for batch in batches(items):
                step = batch_step(view.source.namespace, batch)
                if not ctx.has_step(step):
                    await ctx.report(done=done, total=total, unit="messages", phase_code="plugin.translations:phases.drafting", phase_params={"namespace": view.source.namespace})
                    kept, problems = await draft_batch(provider, model_id, system, view, batch, params.reference_locale)
                    stored += store_drafts(view, kept, params.mode, user["username"], model_label)
                    failed += [f"{view.source.namespace}: {problem}" for problem in problems]
                    await ctx.save_step(step, len(kept))
                done += len(batch)
    await ctx.report(done=total, total=total, unit="messages")
    return {"locale": params.locale, "messages": total, "stored": stored, "failed": failed, "model": model_label}


def current_sources() -> list[CatalogSource]:
    """The catalog sources of this installation."""
    from fastapi_app.lib.plugins.plugin_manager import PluginManager
    from fastapi_app.plugin_api import list_sources

    manager = PluginManager.get_instance()
    installed = {plugin.id: plugin for plugin in manager.state_store.read().installed}
    return list_sources(manager.registry, installed)


async def handle_draft(ctx: JobContext, params: DraftParams) -> dict[str, object]:
    """Handler of the job type."""
    return await run_draft(ctx, params, current_sources())


def register_job_types() -> None:
    """Register ``translations.draft`` (idempotent)."""
    job_type(DRAFT_JOB_TYPE, title="Draft translations", roles=["translator", "admin"], params_model=DraftParams, resumable=True)(handle_draft)


