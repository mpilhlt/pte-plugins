"""
Custom routes for Update Metadata plugin.

Provides options form, metadata update endpoint with SSE progress tracking,
and cancellation support.
"""

import asyncio
import json
import logging
import re
from html import escape
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import HTMLResponse

from fastapi_app.lib.core.dependencies import (
    get_db,
    get_file_storage,
    get_sse_service,
    require_session_id,
)
from fastapi_app.lib.i18n.messages import user_message
from fastapi_app.lib.sse.sse_utils import ProgressBar, send_notification
from fastapi_app.plugin_api import FileRepository, require_admin_user
from fastapi_app.lib.services.metadata_update_utils import update_tei_metadata

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/plugins/update-metadata", tags=["update-metadata"])

# Cancellation token storage
_cancellation_tokens: dict[str, bool] = {}


def _i18n_text(tag: str, key: str, english: str, attrs: str = "", **params: str | int) -> str:
    """
    An element with a message of the plugin's catalog: the English text, which the result page
    translates (`data-i18n`, with `data-i18n-params` for the placeholders, see static/result.html).

    Args:
        tag: Element name
        key: Key in the catalog, without the namespace
        english: English text, shown until the page is translated
        attrs: Further attributes of the element, already escaped
        **params: Values of the placeholders

    Returns:
        The element as HTML
    """
    params_attr = f" data-i18n-params='{escape(json.dumps(params))}'" if params else ""
    # the key is built here, so the i18n check does not take it for a literal key
    full_key = f"plugin.update-metadata:{key}"
    return f'<{tag}{attrs} data-i18n="{full_key}"{params_attr}>{escape(english)}</{tag}>'


def _result_page(title: str, content: str) -> HTMLResponse:
    """
    The result page (static/result.html, with the sandbox client and `pteI18n`).

    Args:
        title: English title of the page
        content: HTML of the page's content

    Returns:
        The page
    """
    from fastapi_app.lib.plugins.plugin_tools import load_plugin_html

    values = {"TITLE": escape(title), "CONTENT": content}
    return HTMLResponse(content=re.sub(r"__(TITLE|CONTENT)__", lambda match: values[match.group(1)], load_plugin_html(__file__, "result.html")))


def _language_kept_html(language_kept: list[dict[str, str]]) -> str:
    """
    Render the TEI files whose registry language was not declared, since their text contradicts it.

    Args:
        language_kept: Entries with stable_id, registry and detected language, from `update_tei_metadata()`

    Returns:
        A summary stat with the list of files, or an empty string if there are none
    """
    if not language_kept:
        return ""
    items = "".join(
        f"<li>{escape(kept['stable_id'])}: "
        + _i18n_text("span", "result.language_kept.item", f"registry {kept['registry']}, text {kept['detected']}", registry=kept['registry'], detected=kept['detected'])
        + "</li>"
        for kept in language_kept
    )
    return f"""
                <div class="stat warning">
                    {_i18n_text("strong", "result.language_kept.label", "Registry language not declared:")} {len(language_kept)}
                    {_i18n_text("div", "result.language_kept.hint", "(the text of these documents reads as another language; please check them)", ' class="hint"')}
                    <ul style="font-size: 0.9em;">{items}</ul>
                </div>"""


class CancellationToken:
    """Cooperative cancellation token for long-running operations."""

    def __init__(self, progress_id: str):
        self.progress_id = progress_id
        _cancellation_tokens[progress_id] = False

    @property
    def is_cancelled(self) -> bool:
        """Check if cancellation was requested."""
        return _cancellation_tokens.get(self.progress_id, False)

    def cleanup(self):
        """Remove token from registry."""
        _cancellation_tokens.pop(self.progress_id, None)


@router.post("/cancel/{progress_id}")
async def cancel_update(progress_id: str):
    """
    Cancel an in-progress metadata update operation.

    Args:
        progress_id: The progress ID to cancel

    Returns:
        Status of the cancellation request
    """
    if progress_id in _cancellation_tokens:
        _cancellation_tokens[progress_id] = True
        return {"status": "cancelled"}
    return {"status": "not_found"}


@router.get("/options", response_class=HTMLResponse)
async def options_form(
    user: dict[str, Any] = Depends(require_admin_user),
):
    """
    Display options form for metadata update configuration.

    Returns HTML form with radio buttons for extraction mode and checkbox
    for force overwrite.
    """
    from fastapi_app.lib.plugins.plugin_tools import load_plugin_html

    html = load_plugin_html(__file__, "options.html")
    return HTMLResponse(content=html)


@router.get("/execute", response_class=HTMLResponse)
async def execute_update(
    force: bool = Query(False, description="Overwrite existing biblStruct elements"),
    extraction_fallback: bool = Query(True, description="Use LLM extraction when DOI lookup fails"),
    limit: int | None = Query(None, description="Limit number of PDFs to process"),
    user: dict[str, Any] = Depends(require_admin_user),
    session_id: str = Depends(require_session_id),
    sse_service=Depends(get_sse_service),
    db=Depends(get_db),
    file_storage=Depends(get_file_storage),
):
    """
    Execute metadata update with SSE progress tracking.

    Updates all TEI files with complete metadata from DOI lookup using CrossRef/DataCite,
    optionally falling back to LLM extraction.

    Args:
        force: If True, overwrite existing biblStruct elements
        extraction_fallback: If True, use LLM extraction when DOI lookup fails
        limit: Maximum number of PDFs to process (for testing)
        user: Authenticated admin
        session_id: Session that receives the SSE progress events

    Returns:
        HTML page with update results and statistics
    """
    # Set up progress tracking
    progress = ProgressBar(sse_service, session_id)
    cancellation_token = CancellationToken(progress.progress_id)

    mode_label = "retrieval + extraction" if extraction_fallback else "retrieval only"
    progress.show(
        label=f"Starting metadata update ({mode_label})...",
        cancellable=True,
        cancel_url=f"/api/plugins/update-metadata/cancel/{progress.progress_id}"
    )
    if hasattr(progress, "set_title"):  # widget titles need an editor core with ProgressBar.set_title()
        progress.set_title("Metadata update")
    await asyncio.sleep(0)  # Yield to allow SSE event delivery

    try:
        file_repo = FileRepository(db)

        # Progress callback
        def on_progress(current: int, total: int, label: str):
            """Update progress bar with current status."""
            progress.set_label(label)
            if total > 0:
                progress.set_value(int((current / total) * 100))

        # Cancellation check
        def is_cancelled() -> bool:
            """Check if user requested cancellation."""
            return cancellation_token.is_cancelled

        # Run update
        logger.info(
            f"Starting metadata update (force={force}, "
            f"extraction_fallback={extraction_fallback}, limit={limit})"
        )
        stats = await update_tei_metadata(
            file_repo=file_repo,
            file_storage=file_storage,
            limit=limit,
            force=force,
            extraction_fallback=extraction_fallback,
            progress_callback=on_progress,
            cancellation_check=is_cancelled
        )
        logger.info(f"Metadata update complete: {stats}")

        # Hide progress
        progress.hide()
        cancellation_token.cleanup()

        # Mode description for results
        if extraction_fallback:
            mode_info = _i18n_text("span", "result.mode_extraction", "DOI lookup (CrossRef/DataCite) with LLM extraction fallback")
        else:
            mode_info = _i18n_text("span", "result.mode_retrieval", "DOI lookup (CrossRef/DataCite) only")

        language_kept_html = _language_kept_html(stats.get('language_kept', []))

        # Generate summary HTML
        content = f"""
            {_i18n_text("h2", "result.title", "Metadata Update Complete")}
            <div class="summary">
                <div class="stat">
                    {_i18n_text("strong", "result.mode", "Mode:")} {mode_info}
                </div>
                <div class="stat">
                    {_i18n_text("strong", "result.processed", "PDFs processed:")} {stats['processed']}
                </div>
                <div class="stat success">
                    {_i18n_text("strong", "result.updated", "TEI files updated:")} {stats['updated']}
                </div>
                <div class="stat warning">
                    {_i18n_text("strong", "result.skipped", "PDFs skipped:")} {stats['skipped']}
                    {_i18n_text("div", "result.skipped_hint", "(no DOI, already have biblStruct, or no useful metadata)", ' class="hint"')}
                </div>
                {language_kept_html}
                <div class="stat error">
                    {_i18n_text("strong", "result.errors", "Errors:")} {stats['errors']}
                </div>
            </div>
            <div class="info">
                {_i18n_text("strong", "result.what.title", "What was updated:")}
                <ul>
                    {_i18n_text("li", "result.what.tei", "TEI documents now contain complete biblStruct elements with metadata")}
                    {_i18n_text("li", "result.what.database", "PDF doc_metadata fields updated in database")}
                    {_i18n_text("li", "result.what.fields", "Includes: title, authors, journal, volume, issue, pages, publisher, DOI, URL")}
                </ul>
            </div>
        """

        # Send success notification
        send_notification(
            sse_service, session_id,
            user_message("plugin.update-metadata:notifications.updated", {"count": stats['updated'], "processed": stats['processed']}),
            "success"
        )

        return _result_page("Metadata Update Results", content)

    except Exception as e:
        # Check if it was a cancellation
        if cancellation_token.is_cancelled or "cancelled" in str(e).lower():
            progress.hide()
            cancellation_token.cleanup()

            content = (
                '<div class="cancelled">'
                + _i18n_text("h2", "cancelled.title", "Update Cancelled")
                + _i18n_text("p", "cancelled.text", "The metadata update was cancelled by the user.")
                + "</div>"
            )

            send_notification(
                sse_service, session_id,
                user_message("plugin.update-metadata:notifications.cancelled"),
                "warning"
            )

            return _result_page("Update Cancelled", content)

        # Other errors
        progress.hide()
        cancellation_token.cleanup()

        logger.error(f"Metadata update failed: {e}", exc_info=True)

        content = (
            '<div class="error-box">'
            + _i18n_text("h2", "failed.title", "Update Failed")
            + _i18n_text("p", "failed.text", "An error occurred during the metadata update.")
            + f'<div class="error-details">{escape(str(e))}</div>'
            + "</div>"
        )

        send_notification(
            sse_service, session_id,
            user_message("plugin.update-metadata:notifications.failed", {"error": str(e)}),
            "danger"
        )

        return _result_page("Update Failed", content)
