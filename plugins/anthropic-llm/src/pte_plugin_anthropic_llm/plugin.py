"""
Anthropic Claude LLM provider plugin.

Registers an AnthropicLLMProvider into the core LLM provider registry
(fastapi_app/lib/llm/) so Claude models are selectable anywhere the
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

from .connector import AnthropicConnector
from .llm_provider import AnthropicLLMProvider

logger = logging.getLogger(__name__)

SECRET_SERVICE_ID = AnthropicConnector.id


class AnthropicLLMPlugin(Plugin):
    """Plugin that registers Anthropic's Claude API as an LLM provider connector."""

    def __init__(self) -> None:
        get_plugin_config(
            "plugin.anthropic-llm.api.key",
            "ANTHROPIC_API_KEY",
            default=None,
            description="API key for Anthropic's Claude API",
            masked=True,
        )
        get_plugin_config(
            "plugin.anthropic-llm.api.url",
            "ANTHROPIC_API_URL",
            default="https://api.anthropic.com/v1",
            description="Base URL for the Anthropic API",
        )

    @property
    def metadata(self) -> dict[str, Any]:
        """Return plugin metadata."""
        return {
            "id": "anthropic-llm",
            "name": "Anthropic Claude",
            "description": "Registers Anthropic's Claude API as an LLM inference provider",
            "category": "inference",
            "version": "1.0.0",
            "required_roles": ["user"],
            "endpoints": [],
        }

    def get_endpoints(self) -> dict[str, Callable]:
        """Return available endpoints."""
        return {}

    async def initialize(self, context: PluginContext) -> None:
        """Register the Claude LLM provider connector.

        A configured shared key (shared infrastructure) is used for everyone;
        without one, users supply their own key (secret service "anthropic").
        """
        # Skip in test mode, mirroring KisskiPlugin's guard, so a live-network-
        # capable provider never silently registers during test runs.
        app_mode = os.environ.get("FASTAPI_APPLICATION_MODE", "development")
        base_url = get_config().get("plugin.anthropic-llm.api.url")
        if app_mode == "testing":
            logger.info("Anthropic LLM provider not registered in testing mode")
        else:
            register_secret_service(
                SECRET_SERVICE_ID,
                AnthropicConnector.label,
                "Used for Claude models in the inference model picker and for features that run on Claude.",
                AnthropicConnector.key_url,
                i18n_prefix="plugin.anthropic-llm:secret",
            )
            LLMProviderRegistry.get_instance().register(
                AnthropicLLMProvider(
                    id=AnthropicConnector.id, label=AnthropicConnector.label, api_key=None, base_url=base_url,
                    secret_service=SECRET_SERVICE_ID,
                    shared_key=lambda: get_config().get("plugin.anthropic-llm.api.key"),
                )
            )
            logger.info("Anthropic LLM provider registered")

    async def cleanup(self) -> None:
        """Unregister the Claude LLM provider connector."""
        LLMProviderRegistry.get_instance().unregister("anthropic")
