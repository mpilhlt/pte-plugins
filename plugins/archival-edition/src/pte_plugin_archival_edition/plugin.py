"""
Archival edition plugin for the PDF-TEI-Editor.

Loaded from outside the editor's source tree via FASTAPI_PLUGIN_PATHS. Registers
the archival edition extractor and the document rules provider that points
documents to the schema and annotation guidelines in this repository.
"""

import logging
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi_app.lib.core.url_cache import UrlCache
from fastapi_app.plugin_api import (
    ExtractorRegistry,
    FrontendExtensionRegistry,
    get_plugin_config,
    Plugin,
    PluginContext,
    register_document_rules_provider,
    register_metadata_fields,
    unregister_document_rules_provider,
    unregister_metadata_fields,
)
from fastapi_app.lib.utils.annotation_rules_utils import AnnotationRuleRef

from .config import (
    AUTHORITY_CONFIG_KEY,
    AUTHORITY_ENV_VAR,
    DEFAULT_AUTHORITY,
    EMBEDDED_EXTRACTOR_ID,
    EXTRACTOR_ID,
    GUIDELINES_MARKDOWN_URL,
    LEGACY_SCHEMA_URLS,
    PLUGIN_ID,
    SCHEMA_URL,
    UPLOAD_DESCRIPTION,
    UPLOAD_VERSION_LABEL,
    VARIANT_ID,
)
from .extractor import LOCAL_SCHEMA, PLUGIN_VERSION, ArchivalEditionExtractor, EmbeddedDescriptionExtractor
from .metadata import METADATA_FIELDS, field_id

try:
    # Editor versions without it download the schema from SCHEMA_URL (GitHub Pages)
    from fastapi_app.lib.core.schema_validator import register_bundled_schema, unregister_bundled_schema
except ImportError:
    register_bundled_schema = None
    unregister_bundled_schema = None

logger = logging.getLogger(__name__)


class ArchivalEditionRulesProvider:
    """Schema URL and guideline references for "Refresh document rules"."""

    def build_editorial_decl_entries(self, variant_id: str, cache: UrlCache) -> list[AnnotationRuleRef]:
        if variant_id != VARIANT_ID:
            return []
        return [{
            "category": "primary",
            "n": "Archival edition annotation guidelines",
            "refs": [{"target": GUIDELINES_MARKDOWN_URL, "content_type": "markdown", "subtype": "human"}],
        }]

    def get_schema_url(self, variant_id: str) -> Optional[str]:
        return SCHEMA_URL if variant_id == VARIANT_ID else None


class ArchivalEditionPlugin(Plugin):
    """Header from the Document Description Form and transcription of photographed archival documents."""

    def __init__(self) -> None:
        get_plugin_config(
            AUTHORITY_CONFIG_KEY,
            AUTHORITY_ENV_VAR,
            default=DEFAULT_AUTHORITY,
            description="Responsible body recorded in publicationStmt/authority of archival edition documents",
        )

    @property
    def metadata(self) -> dict[str, Any]:
        """Return plugin metadata."""
        return {
            "id": PLUGIN_ID,
            "name": "Archival Edition",
            "description": "Extractor for photographed archival documents with a description form, schema and annotation guidelines",
            "category": "extractor",
            "version": PLUGIN_VERSION,
            "required_roles": ["user"],
            "endpoints": [
                {
                    "name": "upload",
                    "label": "Archival document from images…",
                    "icon": "images",
                    "category": "upload",
                    "description": "Describe an archival document in a form and upload its photographs; creates the PDF and the TEI with a transcription",
                    "state_params": [],
                    # opens the editor's "Document from images" dialog with the fields of the variant
                    "image_upload": {
                        "variant": VARIANT_ID,
                        "extractor": EMBEDDED_EXTRACTOR_ID,
                        "extractor_options": {"version_label": UPLOAD_VERSION_LABEL},
                        "doc_id_field": field_id("doc_id"),
                        "label_scheme": "recto-verso",
                        "description": UPLOAD_DESCRIPTION,
                    },
                }
            ],
        }

    def get_endpoints(self) -> dict[str, Callable]:
        """The upload method; the extractors are used through /api/v1/extract."""
        return {"upload": self.upload}

    async def upload(self, context: PluginContext, params: dict[str, Any]) -> dict[str, str]:
        """The upload method opens the editor's dialog (`image_upload`); executing it has nothing to do."""
        return {}

    async def initialize(self, context: PluginContext) -> None:
        """Register the extractor and the document rules provider."""
        ExtractorRegistry.get_instance().register(ArchivalEditionExtractor)
        ExtractorRegistry.get_instance().register(EmbeddedDescriptionExtractor)
        rules_provider = ArchivalEditionRulesProvider()
        register_document_rules_provider(EXTRACTOR_ID, PLUGIN_ID, rules_provider)
        register_document_rules_provider(EMBEDDED_EXTRACTOR_ID, PLUGIN_ID, rules_provider)
        register_metadata_fields([VARIANT_ID], list(METADATA_FIELDS), source=PLUGIN_ID)
        if register_bundled_schema is not None:
            # validate against the schema of the installed plugin, without depending on GitHub Pages
            for url in (SCHEMA_URL, *LEGACY_SCHEMA_URLS):
                register_bundled_schema(url, LOCAL_SCHEMA)
        pb_sync = Path(__file__).parent / "extensions" / "pb-sync.js"
        FrontendExtensionRegistry.get_instance().register_extension(pb_sync, PLUGIN_ID)
        html_view = Path(__file__).parent / "extensions" / "tei-html-view.js"
        FrontendExtensionRegistry.get_instance().register_extension(html_view, PLUGIN_ID)
        logger.info("Archival edition plugin initialized")

    async def cleanup(self) -> None:
        """Unregister the extractor and the document rules provider."""
        ExtractorRegistry.get_instance().unregister(EXTRACTOR_ID)
        ExtractorRegistry.get_instance().unregister(EMBEDDED_EXTRACTOR_ID)
        unregister_document_rules_provider(EXTRACTOR_ID)
        unregister_document_rules_provider(EMBEDDED_EXTRACTOR_ID)
        unregister_metadata_fields(PLUGIN_ID)
        if unregister_bundled_schema is not None:
            for url in (SCHEMA_URL, *LEGACY_SCHEMA_URLS):
                unregister_bundled_schema(url)
