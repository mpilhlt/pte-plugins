"""
Custom routes for Edit History plugin.
"""

import csv
import io
import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse, HTMLResponse
from lxml import etree

from fastapi_app.lib.core.dependencies import (
    get_db,
    get_file_repository,
    get_file_storage,
    require_authenticated_user,
)
from fastapi_app.lib.i18n.messages import user_error
from fastapi_app.lib.models import FileMetadata
from fastapi_app.plugin_api import FileRepository, FileStorage

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/plugins/edit-history", tags=["edit-history"])

# Lifecycle statuses whose names the page translates; other values are shown as they are
KNOWN_STATUSES = {"extraction", "unfinished", "draft", "checked", "in-review", "approved", "candidate", "published"}


def _i18n_text(tag: str, key: str, english: str, **params: str) -> str:
    """An element with a message of the plugin's catalog: the English text, translated by the page (`data-i18n`, with `data-i18n-params`)."""
    from fastapi_app.lib.plugins.plugin_tools import escape_html

    params_attr = f" data-i18n-params='{escape_html(json.dumps(params))}'" if params else ""
    # the key is built here, so the i18n check does not take it for a literal key
    full_key = f"plugin.edit-history:{key}"
    return f'<{tag} data-i18n="{full_key}"{params_attr}>{escape_html(english)}</{tag}>'


def _history_rows(entries: list[dict[str, Any]]) -> list[str]:
    """Table rows of the history page; dates and statuses are rendered in the page's locale."""
    from fastapi_app.lib.plugins.plugin_tools import escape_html

    rows = []
    for entry in entries:
        iso = entry["timestamp"].isoformat()
        doc_link = f'<a href="#" class="doc-link" onclick="sandbox.openDocument(\'{escape_html(entry["stable_id"])}\'); return false;">{escape_html(entry["doc_label"])}</a>'
        description = escape_html(entry["description"]) if entry["description"] else _i18n_text("span", "no_description", "No description")
        status = entry.get("status", "")
        status_html = _i18n_text("span", f"status.{status}", status) if status in KNOWN_STATUSES else escape_html(status)
        rows.append(
            "<tr>"
            f'<td class="date" data-order="{escape_html(iso)}"><time datetime="{escape_html(iso)}">{escape_html(entry["date_str"])}</time></td>'
            f"<td>{escape_html(entry['doc_id'])}</td>"
            f"<td>{doc_link}</td>"
            f"<td>{description}</td>"
            f"<td>{escape_html(entry['who'])}</td>"
            f"<td>{status_html}</td>"
            "</tr>"
        )
    return rows


def _history_page(heading: str, title: str, entries: list[dict[str, Any]]) -> str:
    """The history page (static/history.html) with the heading element and the rows of the entries."""
    from fastapi_app.lib.plugins.plugin_tools import escape_html, load_plugin_html

    values = {"TITLE": escape_html(title), "HEADING": heading, "ROWS": "\n".join(_history_rows(entries))}
    return re.sub(r"__(TITLE|HEADING|ROWS)__", lambda match: values[match.group(1)], load_plugin_html(__file__, "history.html"))


@router.get("/view", response_class=HTMLResponse)
async def view_history(
    collection: str = Query(..., description="Collection ID"),
    variant: str | None = Query(None, description="Variant filter"),
    user: dict[str, Any] = Depends(require_authenticated_user),
):
    """
    View edit history as an HTML page with sortable table.

    Args:
        collection: Collection ID to view
        variant: Optional variant filter
        user: Authenticated user

    Returns:
        HTML page with DataTables-powered table
    """
    from fastapi_app.config import get_settings
    from fastapi_app.lib.repository.file_repository import FileRepository

    settings = get_settings()

    # Check collection access
    from fastapi_app.lib.permissions.user_utils import user_has_collection_access
    if not user_has_collection_access(user, collection, settings.db_dir):
        raise user_error(403, "plugin.edit-history:errors.access_denied", collection=collection)

    try:
        db = get_db()
        file_repo = FileRepository(db)
        file_storage = get_file_storage()

        # Get all files in the collection
        all_files = file_repo.get_files_by_collection(collection)

        # Filter to TEI files only
        tei_files = [f for f in all_files if f.file_type == "tei"]

        # Filter by variant if specified
        if variant and variant not in ("all", ""):
            tei_files = [
                f for f in tei_files if getattr(f, "variant", None) == variant
            ]

        # Extract edit history
        history_entries = []
        for file_metadata in tei_files:
            try:
                content_bytes = file_storage.read_file(file_metadata.id, "tei")
                if not content_bytes:
                    continue

                xml_content = content_bytes.decode("utf-8")
                entries = _extract_revision_info(xml_content, file_metadata)
                history_entries.extend(entries)

            except Exception as e:
                logger.error(f"Failed to parse TEI file {file_metadata.id}: {e}")
                continue

        # Sort by date descending
        history_entries.sort(key=lambda x: x["timestamp"], reverse=True)

        # Generate HTML page
        if variant and variant != "all":
            title = f"Edit history - {collection} ({variant})"
            heading = _i18n_text("h1", "page.title_variant", title, collection=collection, variant=variant)
        else:
            title = f"Edit history - {collection}"
            heading = _i18n_text("h1", "page.title", title, collection=collection)
        html = _history_page(heading, title, history_entries)

        return HTMLResponse(content=html)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to generate edit history view: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/export")
async def export_csv(
    collection: str = Query(..., description="Collection ID"),
    variant: str | None = Query(None, description="Variant filter"),
    user: dict[str, Any] = Depends(require_authenticated_user),
):
    """
    Export edit history as CSV.

    Args:
        collection: Collection ID to export
        variant: Optional variant filter
        user: Authenticated user

    Returns:
        CSV file as streaming response
    """
    from fastapi_app.config import get_settings
    from fastapi_app.lib.repository.file_repository import FileRepository
    from fastapi_app.lib.permissions.user_utils import user_has_collection_access

    settings = get_settings()

    # Check collection access
    if not user_has_collection_access(user, collection, settings.db_dir):
        raise user_error(403, "plugin.edit-history:errors.access_denied", collection=collection)

    try:
        db = get_db()
        file_repo = FileRepository(db)
        file_storage = get_file_storage()

        # Get all files in the collection
        all_files = file_repo.get_files_by_collection(collection)

        # Filter to TEI files only
        tei_files = [f for f in all_files if f.file_type == "tei"]

        # Filter by variant if specified
        if variant and variant not in ("all", ""):
            tei_files = [
                f for f in tei_files if getattr(f, "variant", None) == variant
            ]

        # Extract edit history
        history_entries = []
        for file_metadata in tei_files:
            try:
                content_bytes = file_storage.read_file(file_metadata.id, "tei")
                if not content_bytes:
                    continue

                xml_content = content_bytes.decode("utf-8")
                entries = _extract_revision_info(xml_content, file_metadata)
                history_entries.extend(entries)

            except Exception as e:
                logger.error(f"Failed to parse TEI file {file_metadata.id}: {e}")
                continue

        # Sort by date descending
        history_entries.sort(key=lambda x: x["timestamp"], reverse=True)

        # Generate CSV
        output = io.StringIO()
        writer = csv.writer(output)

        # Write header
        writer.writerow(
            ["Change Date", "Document ID", "Annotation Label", "Change Description", "Annotator ID", "Annotator Name", "Status"]
        )

        # Write data
        for entry in history_entries:
            writer.writerow(
                [
                    entry["date_str"],
                    entry["doc_id"],
                    entry["doc_label"],
                    entry["description"] or "No description",
                    entry.get("who_id", ""),
                    entry["who"],
                    entry.get("status", ""),
                ]
            )

        # Create streaming response
        output.seek(0)
        return StreamingResponse(
            io.BytesIO(output.getvalue().encode("utf-8")),
            media_type="text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="edit-history-{collection}.csv"'
            },
        )

    except Exception as e:
        logger.error(f"Failed to export edit history: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# The dashboard box reads the changes of `limit * RECENT_FILES_FACTOR` most recently updated TEI files
RECENT_FILES_FACTOR = 2


def _accessible_tei_files(user: dict[str, Any], file_repo: FileRepository, db_dir: Path) -> list[FileMetadata]:
    """TEI files in the collections of the non-archived projects the user can access, newest first.

    Admins (`*` role) can access all projects. Files whose collections all belong only to
    archived projects are left out.
    """
    from fastapi_app.lib.utils.project_utils import get_archived_collection_ids, get_visible_projects

    archived = get_archived_collection_ids(db_dir)
    collections = {c for p in get_visible_projects(user, db_dir) for c in p.get("collections", [])}
    if "*" in collections:
        candidates = file_repo.list_files(file_type="tei")
    else:
        by_id: dict[str, FileMetadata] = {}
        for collection in collections - archived:
            for f in file_repo.get_files_by_collection(collection):
                if f.file_type == "tei":
                    by_id[f.stable_id] = f
        candidates = list(by_id.values())
    files = [f for f in candidates if not f.doc_collections or not all(c in archived for c in f.doc_collections)]
    files.sort(key=lambda f: f.updated_at, reverse=True)
    return files


def _history_entries(files: list[FileMetadata], file_storage: FileStorage) -> list[dict]:
    """All changes of the given TEI files, newest first."""
    entries: list[dict] = []
    for file_metadata in files:
        try:
            content_bytes = file_storage.read_file(file_metadata.id, "tei")
            if content_bytes:
                entries.extend(_extract_revision_info(content_bytes.decode("utf-8"), file_metadata))
        except Exception as e:
            logger.error(f"Failed to parse TEI file {file_metadata.id}: {e}")
    entries.sort(key=lambda x: x["timestamp"], reverse=True)
    return entries


@router.get("/all", response_class=HTMLResponse)
async def view_all_history(
    user: dict[str, Any] = Depends(require_authenticated_user),
    file_repo: FileRepository = Depends(get_file_repository),
    file_storage: FileStorage = Depends(get_file_storage),
) -> HTMLResponse:
    """HTML page with all changes in the non-archived projects the user can access, newest first."""
    from fastapi_app.config import get_settings

    settings = get_settings()

    entries = _history_entries(_accessible_tei_files(user, file_repo, settings.db_dir), file_storage)
    title = "Edit history - All projects"
    html = _history_page(_i18n_text("h1", "page.title_all", title), title, entries)
    return HTMLResponse(content=html)


@router.get("/recent")
async def recent_edits(
    limit: int = Query(10, ge=1, le=50, description="Number of changes"),
    user: dict[str, Any] = Depends(require_authenticated_user),
    file_repo: FileRepository = Depends(get_file_repository),
    file_storage: FileStorage = Depends(get_file_storage),
) -> dict[str, list[dict[str, Any]]]:
    """The latest changes in the non-archived projects the user can access (JSON, used by the dashboard box).

    Only the `limit * RECENT_FILES_FACTOR` most recently updated TEI files are read, since
    changes are added when a file is saved.
    """
    from fastapi_app.config import get_settings
    from fastapi_app.plugins.dashboard.documents import DocumentInfoResolver

    files = _accessible_tei_files(user, file_repo, get_settings().db_dir)[: limit * RECENT_FILES_FACTOR]
    resolver = DocumentInfoResolver(file_repo)
    entries: dict[str, dict[str, Any]] = {}
    edits: list[dict[str, Any]] = []
    for entry in _history_entries(files, file_storage)[:limit]:
        stable_id = entry["stable_id"]
        if stable_id not in entries:
            file_metadata = file_repo.get_file_by_stable_id(stable_id)
            if file_metadata is None:
                continue
            entries[stable_id] = resolver.entry(file_metadata)
        edits.append({
            **entries[stable_id],
            "description": entry["description"],
            "who": entry["who"],
            "change_status": entry["status"],
            "when": entry["timestamp"].isoformat(),
        })
    return {"edits": edits}


def _extract_revision_info(xml_content: str, file_metadata) -> list[dict]:
    """
    Extract revision information from TEI document.

    Args:
        xml_content: TEI XML content as string
        file_metadata: File metadata object

    Returns:
        List of revision entries (one per change element)
    """
    try:
        from fastapi_app.lib.utils.tei_utils import get_artifact_label, get_annotator_name

        root = etree.fromstring(xml_content.encode("utf-8"))
        ns = {
            "tei": "http://www.tei-c.org/ns/1.0",
        }

        doc_label = get_artifact_label(root) or "Untitled"

        # Get ALL change elements
        change_elements = root.findall(".//tei:teiHeader/tei:revisionDesc/tei:change", ns)

        if not change_elements:
            return []

        # Get doc_id from file metadata
        doc_id = file_metadata.doc_id or "Unknown"

        # Extract all changes
        results = []
        for change in change_elements:
            # Extract change information
            when = change.get("when", "")
            who_attr = change.get("who", "")
            who_id = who_attr.lstrip("#")
            status = change.get("status", "")

            # Look up full name from respStmt using @xml:id
            who_name = get_annotator_name(root, who_attr)

            # Get description from text content or desc subelement
            desc_elem = change.find("tei:desc", ns)
            desc_text = " ".join("".join(desc_elem.itertext()).split()) if desc_elem is not None else ""
            if desc_text:
                description = desc_text
            elif change.text:
                description = change.text.strip()
            else:
                description = ""

            # Parse timestamp
            try:
                timestamp = datetime.fromisoformat(when.replace("Z", "+00:00"))
                # Remove timezone info for consistent comparison
                if timestamp.tzinfo is not None:
                    timestamp = timestamp.replace(tzinfo=None)
            except (ValueError, AttributeError):
                timestamp = datetime.now()

            results.append({
                "timestamp": timestamp,
                "date_str": timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                "doc_id": doc_id,
                "doc_label": doc_label,
                "description": description,
                "who_id": who_id,
                "who": who_name,
                "status": status,
                "stable_id": file_metadata.stable_id,
            })

        return results

    except Exception as e:
        logger.error(f"Error extracting revision info: {e}")
        return []
