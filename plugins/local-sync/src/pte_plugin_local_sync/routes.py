"""
Custom routes for Local Sync plugin.
"""

import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse

from fastapi_app.lib.core.dependencies import get_sse_service
from fastapi_app.lib.core.sessions import SessionManager
from fastapi_app.lib.i18n.messages import user_error
from fastapi_app.plugin_api import get_session_manager, require_authenticated_user
from pte_plugin_local_sync.plugin import i18n_text, report_page

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/plugins/local-sync", tags=["local-sync"])


def _error_page(content: str) -> HTMLResponse:
    """A report page with an error message."""
    return HTMLResponse(content=report_page("Local Sync", content))


@router.get("/preview", response_class=HTMLResponse)
async def preview_sync(
    collection: str = Query(..., description="Collection ID"),
    variant: str = Query("all", description="Variant filter"),
    user: dict[str, Any] = Depends(require_authenticated_user),
):
    """
    Preview sync changes without applying them.

    Args:
        collection: Collection ID to sync
        variant: Variant filter
        user: Authenticated user

    Returns:
        HTML page with preview of changes
    """
    from fastapi_app.config import get_settings
    from fastapi_app.lib.permissions.user_utils import user_has_collection_access
    from fastapi_app.lib.utils.config_utils import get_config

    settings = get_settings()

    # Check collection access
    if not user_has_collection_access(user, collection, settings.db_dir):
        raise user_error(403, "plugin.local-sync:errors.access_denied", collection=collection)

    try:
        # Get configuration
        config = get_config()
        repo_path = config.get("plugin.local-sync.repo.path")
        backup_enabled = config.get("plugin.local-sync.backup", default=True)

        if not repo_path:
            return _error_page(i18n_text("p", "errors.no_repo_path", "Error: Repository path not configured"))

        repo_path_obj = Path(repo_path)
        if not repo_path_obj.exists():
            return _error_page(i18n_text("p", "errors.repo_path_missing", f"Error: Repository path does not exist: {repo_path}", path=str(repo_path)))

        # Run sync in dry-run mode
        from pte_plugin_local_sync.plugin import LocalSyncPlugin
        plugin = LocalSyncPlugin()

        # Create a simple context object for the plugin
        class SimpleContext:
            pass

        context = SimpleContext()
        context.user = user

        results = await plugin._sync_collection(
            collection, variant, repo_path_obj, backup_enabled, dry_run=True, context=context
        )

        # Generate HTML report with details
        html = plugin._generate_detailed_report_html(results, collection, variant, is_preview=True)

        return HTMLResponse(content=html)

    except Exception as e:
        logger.error(f"Failed to preview sync: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/execute", response_class=HTMLResponse)
async def execute_sync(
    collection: str = Query(..., description="Collection ID"),
    variant: str = Query("all", description="Variant filter"),
    user: dict[str, Any] = Depends(require_authenticated_user),
    session_manager: SessionManager = Depends(get_session_manager),
    sse_service=Depends(get_sse_service),
):
    """
    Execute sync changes.

    Args:
        collection: Collection ID to sync
        variant: Variant filter
        user: Authenticated user
        session_manager: Session manager, to notify all sessions of updated files

    Returns:
        HTML page with sync results (statistics only)
    """
    from fastapi_app.config import get_settings
    from fastapi_app.lib.permissions.user_utils import user_has_collection_access
    from fastapi_app.lib.utils.config_utils import get_config

    settings = get_settings()

    # Check collection access
    if not user_has_collection_access(user, collection, settings.db_dir):
        raise user_error(403, "plugin.local-sync:errors.access_denied", collection=collection)

    try:
        # Get configuration
        config = get_config()
        repo_path = config.get("plugin.local-sync.repo.path")
        backup_enabled = config.get("plugin.local-sync.backup", default=True)

        if not repo_path:
            return _error_page(i18n_text("p", "errors.no_repo_path", "Error: Repository path not configured"))

        repo_path_obj = Path(repo_path)
        if not repo_path_obj.exists():
            return _error_page(i18n_text("p", "errors.repo_path_missing", f"Error: Repository path does not exist: {repo_path}", path=str(repo_path)))

        # Run sync in execute mode
        from pte_plugin_local_sync.plugin import LocalSyncPlugin
        plugin = LocalSyncPlugin()

        # Create a simple context object for the plugin
        class SimpleContext:
            pass

        context = SimpleContext()
        context.user = user

        results = await plugin._sync_collection(
            collection, variant, repo_path_obj, backup_enabled, dry_run=False, context=context
        )

        # Notify all sessions about collection updates if any occurred
        updated_count = len(results.get("updated_collection", []))
        logger.debug(f"Sync complete: {updated_count} files updated in collection")

        if updated_count > 0:
            from fastapi_app.lib.sse.sse_utils import broadcast_to_all_sessions
            logger.debug(f"Broadcasting fileDataChanged event to all sessions")
            notified = broadcast_to_all_sessions(
                sse_service=sse_service,
                session_manager=session_manager,
                event_type="fileDataChanged",
                data={
                    "reason": "local_sync",
                    "collection": collection,
                    "count": updated_count
                },
                logger=logger
            )
            logger.debug(f"Broadcast sent to {notified} sessions")
        else:
            logger.debug("No collection updates, skipping broadcast")

        # Generate HTML report with statistics only
        html = plugin._generate_summary_report_html(results, is_preview=False)

        return HTMLResponse(content=html)

    except Exception as e:
        logger.error(f"Failed to execute sync: {e}")
        raise HTTPException(status_code=500, detail=str(e))
