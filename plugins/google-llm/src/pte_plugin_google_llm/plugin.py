"""
Google Gemini LLM provider plugin.

Registers a GoogleLLMProvider into the core LLM provider registry
(fastapi_app/lib/llm/) so Gemini models are selectable anywhere the
registry is consumed (e.g. the annotation-review plugin), following the
same registration lifecycle as plugins/kisski/src/pte_plugin_kisski/plugin.py. This
plugin has no menu endpoints of its own - it only contributes a connector
to the registry.
"""

import logging
import os
from typing import Any, Callable

from fastapi_app.plugin_api import get_config, get_plugin_config, LLMProviderRegistry, Plugin, PluginContext
from fastapi_app.lib.secrets import register_secret_service

from .connector import GoogleConnector
from .llm_provider import GoogleLLMProvider

logger = logging.getLogger(__name__)

SECRET_SERVICE_ID = GoogleConnector.id


class GoogleLLMPlugin(Plugin):
    """Plugin that registers Google's Gemini API as an LLM provider connector."""

    def __init__(self) -> None:
        get_plugin_config(
            "plugin.google-llm.api.key",
            "GEMINI_API_KEY",
            default=None,
            description="API key for Google's Gemini API (Google AI Studio)",
            masked=True,
        )

    @property
    def metadata(self) -> dict[str, Any]:
        """Return plugin metadata."""
        return {
            "id": "google-llm",
            "name": "Google Gemini",
            "description": "Registers Google's Gemini API as an LLM inference provider",
            "category": "inference",
            "version": "1.0.0",
            "required_roles": ["user"],
            "endpoints": [],
        }

    def get_endpoints(self) -> dict[str, Callable]:
        """Return available endpoints."""
        return {}

    async def initialize(self, context: PluginContext) -> None:
        """Register the Gemini LLM provider connector.

        A configured shared key is used for everyone; without one, users supply
        their own key (secret service "google").
        """
        # Skip in test mode, mirroring KisskiPlugin's guard, so a live-network-
        # capable provider never silently registers during test runs.
        app_mode = os.environ.get("FASTAPI_APPLICATION_MODE", "development")
        if app_mode == "testing":
            logger.info("Google LLM provider not registered in testing mode")
        else:
            register_secret_service(
                SECRET_SERVICE_ID,
                GoogleConnector.label,
                "Used for Gemini models in the inference model picker.",
                GoogleConnector.key_url,
                i18n_prefix="plugin.google-llm:secret",
            )
            LLMProviderRegistry.get_instance().register(
                GoogleLLMProvider(
                    id=GoogleConnector.id, label=GoogleConnector.label, api_key=None, secret_service=SECRET_SERVICE_ID,
                    shared_key=lambda: get_config().get("plugin.google-llm.api.key"),
                )
            )
            logger.info("Google LLM provider registered")

    async def cleanup(self) -> None:
        """Unregister the Gemini LLM provider connector."""
        LLMProviderRegistry.get_instance().unregister("google")
