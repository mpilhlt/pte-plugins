"""
Translation plugin (mpilhlt/pdf-tei-editor#1261): edit the catalogs of the core and the plugins,
draft new languages with a language model, publish them on this instance and export them for upstream.

Only users with the role ``translator`` or ``admin`` see and use it.
"""

import logging
from typing import Any, Callable

from fastapi_app.plugin_api import Plugin, PluginContext, ensure_roles

logger = logging.getLogger(__name__)

TRANSLATOR_ROLE = {
    "id": "translator",
    "roleName": "Translator",
    "description": "Edit the translations of the interface, draft new languages and propose them upstream",
}


class TranslationsPlugin(Plugin):
    """The page of the translation tools and its draft job."""

    @property
    def metadata(self) -> dict[str, Any]:
        """Return plugin metadata."""
        return {
            "id": "translations",
            "name": "Translations",
            "description": "Edit the translations of the interface, draft new languages with a language model and export them for upstream",
            "version": "1.0.0",
            "category": "admin-system",
            "required_roles": ["translator", "admin"],
            "endpoints": [
                {
                    "name": "show",
                    "label": "Translations",
                    "description": "Edit the translations of the interface and draft new languages",
                    "icon": "translate",
                    "state_params": [],
                    "url_openable": True,
                },
            ],
        }

    def get_endpoints(self) -> dict[str, Callable]:
        """Return available endpoints."""
        return {"show": self.show}

    async def initialize(self, context: PluginContext) -> None:
        """Add the translator role, register the draft job and drop what a release made redundant."""
        from fastapi_app.config import get_settings

        from .drafting import register_job_types

        try:
            added = ensure_roles(get_settings().db_dir, [TRANSLATOR_ROLE])
            if added:
                logger.info(f"Added roles {added}")
        except Exception as error:  # noqa: BLE001 - the plugin works without the role entry
            logger.warning(f"Cannot add the translator role: {error}")
        register_job_types()
        try:
            absorb_released()
        except Exception as error:  # noqa: BLE001 - a broken workspace file must not stop the start
            logger.warning(f"Cannot check the workspace against the shipped catalogs: {error}")

    async def show(self, context: PluginContext, params: dict[str, Any]) -> dict[str, Any]:
        """The page of the plugin."""
        return {"outputUrl": "/api/plugins/translations/view"}


def absorb_released() -> None:
    """Remove workspace and instance messages that the shipped catalogs now contain unchanged."""
    from fastapi_app.plugin_api import list_instance_locales

    from .catalogs import absorb, load_view
    from .drafting import current_sources
    from .workspace import list_locales

    locales = sorted(set(list_locales()) | set(list_instance_locales()))
    if not locales:
        return
    for source in current_sources():
        for locale in locales:
            removed, unpublished = absorb(load_view(source, locale))
            if removed or unpublished:
                logger.info(f"{source.namespace} {locale}: {removed} workspace and {unpublished} instance messages are now shipped")
