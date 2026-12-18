"""
Custom routes for RNG Converter plugin.
"""

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, Response

from fastapi_app.lib.core.dependencies import (
    get_db,
    get_file_storage,
)
from pte_plugin_rng_converter.rng_generator import generate_rng_schema
from fastapi_app.lib.i18n.messages import user_error
from fastapi_app.plugin_api import load_plugin_html, require_authenticated_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/plugins/rng-converter", tags=["rng-converter"])


@router.get("/info", response_class=HTMLResponse)
async def info_page(
    user: dict[str, Any] = Depends(require_authenticated_user),
) -> HTMLResponse:
    """
    The description shown in the plugin dialog above its Export button (static/info.html).

    Args:
        user: Authenticated user

    Returns:
        HTML page
    """
    return HTMLResponse(content=load_plugin_html(__file__, "info.html"))


@router.get("/download")
async def download_rng(
    file_id: str = Query(..., description="TEI file stable ID"),
    variant: str = Query("rng-schema", description="Variant name for the schema"),
    user: dict[str, Any] = Depends(require_authenticated_user),
):
    """
    Generate and download RelaxNG schema from TEI document.

    Args:
        file_id: TEI file stable ID
        variant: Variant name for the schema
        user: Authenticated user

    Returns:
        RelaxNG schema as XML file
    """
    from fastapi_app.config import get_settings
    from fastapi_app.lib.repository.file_repository import FileRepository

    settings = get_settings()

    try:
        db = get_db()
        file_repo = FileRepository(db)
        file_storage = get_file_storage()

        # Get file metadata
        file_metadata = file_repo.get_file_by_stable_id(file_id)
        if not file_metadata:
            raise user_error(404, "plugin.rng-converter:errors.file_not_found")

        # Check file type
        if file_metadata.file_type != "tei":
            raise user_error(400, "plugin.rng-converter:errors.not_tei")

        # Check access via collections
        from fastapi_app.lib.permissions.user_utils import user_has_collection_access

        user_has_access = False
        for collection_id in file_metadata.doc_collections or []:
            if user_has_collection_access(user, collection_id, settings.db_dir):
                user_has_access = True
                break

        if not user_has_access:
            raise user_error(403, "plugin.rng-converter:errors.access_denied")

        # Read file content
        content_bytes = file_storage.read_file(file_metadata.id, "tei")
        if not content_bytes:
            raise user_error(404, "plugin.rng-converter:errors.content_not_found")

        xml_content = content_bytes.decode("utf-8")

        # Generate RNG schema
        rng_schema = generate_rng_schema(
            xml_content=xml_content,
            variant=variant,
            base_url="",  # Not used anymore since we removed validation instructions
            options={
                "schema_strictness": "balanced",
                "include_namespaces": True,
                "add_documentation": True,
            },
        )

        # Return as downloadable XML file
        filename = f"{file_metadata.doc_id or 'schema'}-{variant}.rng"
        return Response(
            content=rng_schema,
            media_type="application/xml",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"'
            },
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to generate RNG schema: {e}")
        raise user_error(500, "plugin.rng-converter:errors.failed", error=str(e))
