"""
RNG Converter Plugin.

This plugin converts TEI XML documents to RelaxNG schemas.
"""

import logging
from typing import Any, Callable

from fastapi_app.lib.i18n.messages import user_message
from fastapi_app.plugin_api import Plugin, PluginContext

logger = logging.getLogger(__name__)


class RngConverterPlugin(Plugin):
    """
    Plugin that converts TEI documents to RelaxNG schemas.
    """

    @property
    def metadata(self) -> dict[str, Any]:
        """Return plugin metadata."""
        return {
            "id": "rng-converter",
            "name": "RelaxNG Schema Generator",
            "description": "Generate RelaxNG schema from TEI document structure",
            "version": "1.0.0",
            "category": "converter",
            "required_roles": ["reviewer"],
            "endpoints": [
                {
                    "name": "convert_to_rng",
                    "label": "Generate RelaxNG schema",
                    "description": "Create a RelaxNG schema from the current TEI document",
                    "icon": "diagram-3",
                    "state_params": ["xml", "variant"],
                },
            ],
        }

    def get_endpoints(self) -> dict[str, Callable]:
        """Return available endpoints."""
        return {
            "convert_to_rng": self.convert_to_rng,
        }

    async def convert_to_rng(
        self, context: PluginContext, params: dict[str, Any]
    ) -> dict[str, Any]:
        """
        Generate RelaxNG schema from current TEI document.

        Args:
            context: Plugin context
            params: Parameters including 'xml' (file ID) and 'variant'

        Returns:
            URL of the description page and the export URL of the schema
        """
        xml_file_id = params.get("xml")
        if not xml_file_id:
            # shown in the user's language by the editor
            return {"error": user_message("plugin.rng-converter:errors.no_document").model_dump()}

        variant = params.get("variant", "rng-schema")

        # Build export URL for the built-in export button
        export_url = f"/api/plugins/rng-converter/download?file_id={xml_file_id}&variant={variant}"

        # Page with a description (static/info.html) - the export button is provided by the framework
        return {
            "outputUrl": "/api/plugins/rng-converter/info",
            "exportUrl": export_url,
            "xml": xml_file_id,
            "variant": variant,
        }
