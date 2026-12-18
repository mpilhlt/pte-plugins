"""
Core logic for the GROBID "reload feature file" reviewer action.

Separated from plugin.py (the trigger endpoint) and routes.py (the preview/
execute HTTP routes) so both can share the same precondition checks and
business logic without duplicating it. See the "Reload feature file" section
of README.md for the full rationale.
"""

import asyncio
import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from fastapi_app.lib.i18n.messages import UserMessage, user_message
from fastapi_app.lib.models.models import FileMetadata, FileUpdate
from fastapi_app.lib.permissions.access_control import check_file_access
from fastapi_app.lib.plugins.plugin_tools import (
    escape_html,
    wrap_html_with_sandbox_client,
)
from fastapi_app.plugin_api import FileRepository, FileStorage
from pte_plugin_grobid.cache import cache_training_data
from pte_plugin_grobid.errors import GrobidUserError
from pte_plugin_grobid.extractor import GrobidTrainingExtractor
from pte_plugin_grobid.handlers.training import TrainingHandler
from pte_plugin_grobid.pdf_source import get_source_pdf
from pte_plugin_grobid.sync import parse_encoding_labels, set_pdf_hash_label, set_revision_label


class ReloadPreconditionError(Exception):
    """Raised when the target document cannot be resolved for a reload; `user_message` says why."""

    def __init__(self, message: UserMessage):
        super().__init__(message.message)
        self.user_message = message


@dataclass
class ReloadTarget:
    """The document a feature-file reload would act on."""

    file_meta: FileMetadata
    tei_content: str
    doc_id: str
    variant_id: str
    flavor: str
    old_revision: str | None
    pdf_path: Path
    # Content hash (file id) of the PDF the version was made from; the cache entry is stored under it
    pdf_hash: str | None = None
    # Whether the document has no `pdf-hash` label yet (extracted before it was recorded)
    adds_pdf_hash: bool = False
    # Whether the `pdf-hash` label names an earlier PDF: the version was attached to a PDF made by
    # writing its text corrections page by page, which does not update the feature file
    replaces_pdf_hash: bool = False


@dataclass
class ReloadResult:
    """Outcome of actually performing the reload."""

    grobid_revision: str
    updated_label: bool

    @property
    def user_message(self) -> UserMessage:
        if self.updated_label:
            return user_message("plugin.grobid:reload.done_labels_updated", {"revision": self.grobid_revision})
        return user_message("plugin.grobid:reload.done", {"revision": self.grobid_revision})

    @property
    def message(self) -> str:
        return self.user_message.message


def resolve_reload_target(
    file_repo: FileRepository,
    file_storage: FileStorage,
    stable_id: str,
    user: dict | None,
) -> ReloadTarget:
    """
    Resolve and validate the document a feature-file reload would target.

    Read-only: does not contact GROBID or write anything. Raises
    ReloadPreconditionError with a user-facing message if the document
    cannot be resolved, including when *user* lacks edit access to it -
    the reviewer role alone does not imply edit access to every document
    (e.g. in owner-based or granular access-control mode).
    """
    file_meta = file_repo.get_file_by_stable_id(stable_id)
    if not file_meta or file_meta.file_type != "tei":
        raise ReloadPreconditionError(user_message("plugin.grobid:reload.errors.no_document"))

    if not check_file_access(file_meta, user, "edit"):
        raise ReloadPreconditionError(user_message("plugin.grobid:reload.errors.no_permission"))

    content_bytes = file_storage.read_file(file_meta.id, "tei")
    if not content_bytes:
        raise ReloadPreconditionError(user_message("plugin.grobid:reload.errors.no_content"))
    tei_content = content_bytes.decode("utf-8")

    labels = parse_encoding_labels(tei_content)
    variant_id = labels.get("variant-id")
    if not variant_id or not variant_id.startswith("grobid.training."):
        raise ReloadPreconditionError(user_message("plugin.grobid:reload.errors.not_training_document"))

    doc_id = file_meta.doc_id
    # The PDF the version was made from (pdf-tei-editor#944), not necessarily the document's
    # most recent PDF
    pdf_file = get_source_pdf(file_repo, file_meta)
    if not pdf_file:
        raise ReloadPreconditionError(user_message("plugin.grobid:reload.errors.no_pdf"))
    pdf_path = file_storage.get_file_path(pdf_file.id, "pdf")
    if not pdf_path:
        raise ReloadPreconditionError(user_message("plugin.grobid:reload.errors.pdf_missing"))
    recorded_hash = labels.get("pdf-hash")
    replaces_pdf_hash = bool(recorded_hash) and recorded_hash != pdf_file.id
    if replaces_pdf_hash and not written_page_by_page(pdf_file):
        raise ReloadPreconditionError(user_message("plugin.grobid:reload.errors.pdf_replaced"))

    return ReloadTarget(
        file_meta=file_meta,
        tei_content=tei_content,
        doc_id=doc_id,
        variant_id=variant_id,
        flavor=labels.get("flavor", "default"),
        old_revision=labels.get("revision"),
        pdf_path=pdf_path,
        pdf_hash=pdf_file.id,
        adds_pdf_hash=recorded_hash is None,
        replaces_pdf_hash=replaces_pdf_hash,
    )


def written_page_by_page(pdf_file: FileMetadata) -> bool:
    """
    Whether the PDF was made by writing the text corrections of some pages of a document into its
    text layer ("Write text corrections to PDF" for a node), which attaches the version to the
    corrected PDF without updating its feature file (plugin API 1.11); False with older cores.
    """
    try:
        from fastapi_app.plugin_api import pending_text_correction_pages
    except ImportError:
        return False
    return bool(pending_text_correction_pages(pdf_file.file_metadata or {}))


def check_grobid_revision(grobid_server_url: str) -> tuple[str, str]:
    """Check GROBID health and return (version, revision). Raises RuntimeError on failure."""
    extractor = GrobidTrainingExtractor()
    extractor._check_grobid_health(grobid_server_url)
    return extractor._get_grobid_version(grobid_server_url)


async def perform_reload(
    target: ReloadTarget,
    grobid_server_url: str,
    file_repo: FileRepository,
    file_storage: FileStorage,
) -> ReloadResult:
    """
    Re-fetch the training package from GROBID and refresh the cache entry.

    Overwrites the training-data cache for (doc_id, current GROBID revision,
    PDF the version was made from). If that revision differs from the one recorded in the TEI,
    patches the `revision` label in place, and adds the `pdf-hash` label if the
    document has none (same stable_id, no new version) - the `<text>` content
    and any human corrections are never touched.

    If the version was attached to a PDF with text corrections written page by page
    (`replaces_pdf_hash`), the feature file of that PDF replaces the one of the earlier PDF, and
    the `pdf-hash` label is set to it, by the corrected-PDF handler (text_corrections.py): it
    refuses a feature file that matches fewer lines of the document than the earlier one.

    Raises RuntimeError if GROBID is unreachable or the fetch fails, or if the feature file of a
    corrected PDF does not match the document.
    """
    if target.replaces_pdf_hash:
        return await _reload_for_corrected_pdf(target, file_repo, file_storage)

    _, grobid_revision = check_grobid_revision(grobid_server_url)

    training_handler = TrainingHandler()
    temp_dir, extracted_files = await asyncio.to_thread(
        training_handler._fetch_training_package,
        str(target.pdf_path),
        grobid_server_url,
        target.flavor,
    )
    try:
        cache_training_data(target.doc_id, grobid_revision, target.flavor, temp_dir, extracted_files, pdf_hash=target.pdf_hash)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

    updated_label = False
    new_content = target.tei_content
    if target.old_revision and target.old_revision != grobid_revision:
        new_content = set_revision_label(new_content, target.old_revision, grobid_revision)
    if target.pdf_hash and target.adds_pdf_hash:
        new_content = set_pdf_hash_label(new_content, target.pdf_hash)
    if new_content != target.tei_content:
        updated_label = _save_content(target, new_content, file_repo, file_storage)

    return ReloadResult(grobid_revision=grobid_revision, updated_label=updated_label)


def _save_content(target: ReloadTarget, new_content: str, file_repo: FileRepository, file_storage: FileStorage) -> bool:
    """Store the document with updated labels under the same stable_id; whether its content changed."""
    new_bytes = new_content.encode("utf-8")
    saved_hash, _ = file_storage.save_file(new_bytes, target.file_meta.file_type, increment_ref=False)
    if saved_hash == target.file_meta.id:
        return False
    file_repo.update_file(target.file_meta.id, FileUpdate(id=saved_hash, file_size=len(new_bytes)))
    return True


async def _reload_for_corrected_pdf(target: ReloadTarget, file_repo: FileRepository, file_storage: FileStorage) -> ReloadResult:
    """perform_reload() for a version attached to a PDF with text corrections written page by page."""
    from fastapi_app.plugin_api import CorrectedPdfMismatch
    from pte_plugin_grobid.text_corrections import corrected_pdf_handler

    assert target.pdf_hash is not None
    try:
        new_content = await asyncio.to_thread(corrected_pdf_handler, target.tei_content, target.doc_id, target.pdf_path, target.pdf_hash, frozenset())
    except CorrectedPdfMismatch as e:
        lines = ", ".join(str(line + 1) for line in e.lines[:20]) + (", …" if len(e.lines) > 20 else "")
        raise GrobidUserError("plugin.grobid:reload.errors.mismatch", error=str(e), lines=lines) from e
    _save_content(target, new_content, file_repo, file_storage)
    return ReloadResult(grobid_revision=parse_encoding_labels(new_content).get("revision", ""), updated_label=True)


_PAGE_STYLE = """
body { font-family: sans-serif; padding: 20px; max-width: 700px; margin: 0 auto; }
h2 { color: #333; border-bottom: 2px solid #ddd; padding-bottom: 10px; }
.notice { background: #fff3cd; border: 1px solid #ffc107; padding: 15px; margin: 20px 0; border-radius: 4px; }
.notice strong { color: #856404; }
table { border-collapse: collapse; margin: 15px 0; width: 100%; }
th, td { text-align: left; padding: 6px 12px; border-bottom: 1px solid #ddd; }
.error { color: #842029; background: #f8d7da; border: 1px solid #f5c2c7; padding: 12px; border-radius: 4px; }
.success { color: #0f5132; background: #d1e7dd; border: 1px solid #badbcc; padding: 12px; border-radius: 4px; }
"""

# Translates the texts rendered in English with a message code (`data-i18n-msg`, see `_text()`) into
# the locale of the page (window.pteI18n of the sandbox client), then runs the `onTranslated` callbacks
_TRANSLATE_SCRIPT = """<script>
(window.pteI18n ? pteI18n.ready : Promise.resolve()).then(function () {
  if (window.pteI18n) {
    document.documentElement.lang = pteI18n.locale;
    document.querySelectorAll('[data-i18n-msg]').forEach(function (element) {
      element.textContent = pteI18n.translateServerMessage(JSON.parse(element.getAttribute('data-i18n-msg')));
    });
    document.title = document.querySelector('h2').textContent;
  }
  window.onTranslated.forEach(function (callback) { callback(); });
});
</script>"""


def _text(message: UserMessage | str, tag: str = "span", css: str = "") -> str:
    """
    An element with a message: its English text, and its code and parameters for the translation
    in the browser (`_TRANSLATE_SCRIPT`); a plain string (e.g. an exception text) as it is.
    """
    attrs = f" class='{css}'" if css else ""
    if isinstance(message, UserMessage):
        attrs += f" data-i18n-msg=\"{escape_html(json.dumps(message.model_dump()))}\""
        text = message.message
    else:
        text = message
    return f"<{tag}{attrs}>{escape_html(text)}</{tag}>"


def _page(body: str) -> str:
    title = user_message("plugin.grobid:reload.title")
    return wrap_html_with_sandbox_client(
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<title>{escape_html(title.message)}</title>"
        f"<style>{_PAGE_STYLE}</style><script>window.onTranslated = [];</script></head><body>"
        f"{_text(title, 'h2')}{body}{_TRANSLATE_SCRIPT}</body></html>"
    )


def _error_message(error: Exception) -> UserMessage:
    """The message of a failed reload: that of a GrobidUserError, else the exception text in a sentence."""
    if isinstance(error, (GrobidUserError, ReloadPreconditionError)):
        return error.user_message
    return user_message("plugin.grobid:reload.errors.failed", {"error": str(error)})


def render_precondition_error_html(message: UserMessage | str) -> str:
    """Render the preview page shown when the document cannot be resolved."""
    return _page(_text(message, "div", "error"))


def _row(label: UserMessage, value: str) -> str:
    return f"<tr>{_text(label, 'th')}<td>{escape_html(value)}</td></tr>"


def render_preview_html(
    target: ReloadTarget, live_revision: str | None, live_error: str | UserMessage | None
) -> str:
    """
    Render the reviewer confirmation page shown before executing a reload. `live_error`: why the
    revision of the GROBID server is unknown, an exception text of the request or a message.
    """
    if isinstance(live_error, UserMessage):
        revision_html = _text(live_error, "p", "error")
    elif live_error:
        revision_html = _text(user_message("plugin.grobid:reload.preview.unreachable", {"error": live_error}), "p", "error")
    else:
        will_update = bool(
            live_revision and target.old_revision and live_revision != target.old_revision
        )
        revision_html = (
            "<table>"
            + f"<tr>{_text(user_message('plugin.grobid:reload.preview.document_revision'), 'th')}"
            + (f"<td>{escape_html(target.old_revision)}</td>" if target.old_revision else _text(user_message("plugin.grobid:reload.preview.none"), "td"))
            + "</tr>"
            + f"<tr>{_text(user_message('plugin.grobid:reload.preview.server_revision'), 'th')}"
            + (f"<td>{escape_html(live_revision)}</td>" if live_revision else _text(user_message("plugin.grobid:reload.preview.unknown"), "td"))
            + "</tr></table>"
        )
        revision_html += _text(
            user_message("plugin.grobid:reload.preview.label_updated") if will_update else user_message("plugin.grobid:reload.preview.label_current"),
            "p",
        )
        if target.replaces_pdf_hash:
            revision_html += _text(user_message("plugin.grobid:reload.preview.corrected_pdf"), "p")
        if target.adds_pdf_hash:
            revision_html += _text(user_message("plugin.grobid:reload.preview.adds_pdf_hash"), "p")

    body = (
        _text(user_message("plugin.grobid:reload.preview.notice"), "div", "notice")
        + "<table>"
        + _row(user_message("plugin.grobid:reload.preview.document"), target.doc_id)
        + _row(user_message("plugin.grobid:reload.preview.variant"), target.variant_id)
        + "</table>"
        + revision_html
        + _text(user_message("plugin.grobid:reload.preview.proceed"), "p")
    )
    return _page(body)


def render_result_html(result: ReloadResult) -> str:
    """Render the execute-result page: a summary plus a sandbox-driven toast and reload."""
    body = (
        _text(result.user_message, "div", "success")
        + "<script>"
        + "window.onTranslated.push(function () {"
        + "sandbox.notify(document.querySelector('.success').textContent, 'success', 'check-circle');"
        + "sandbox.reloadCurrentDocument();"
        + "});"
        + "</script>"
    )
    return _page(body)


def render_error_html(message: UserMessage | str | Exception) -> str:
    """Render the execute-result page shown when the reload failed."""
    if isinstance(message, Exception):
        message = _error_message(message)
    return _page(_text(message, "div", "error"))
