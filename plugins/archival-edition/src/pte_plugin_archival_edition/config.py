"""Configuration of the archival edition plugin."""

import json
from pathlib import Path

from fastapi_app.plugin_api import get_config

MANIFEST_FILE = Path(__file__).parent / "pte-plugin.json"


def read_manifest_version() -> str:
    """The plugin version, declared once in pte-plugin.json (which also holds the compatible editor versions)."""
    try:
        return str(json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))["version"])
    except (OSError, ValueError, KeyError):
        return "0.0.0"


EXTRACTOR_ID = "archival-edition"
EMBEDDED_EXTRACTOR_ID = "archival-edition-embedded"
# Label of the first TEI version of a document created by the upload method
UPLOAD_VERSION_LABEL = "Upload from images"
UPLOAD_DESCRIPTION = "Fill in the description as on the paper form and add the photographs. The PDF keeps the photographs and the description; the TEI document gets the description in its header and, if you choose, a transcription by a vision model."
VARIANT_ID = "archival-edition"
PLUGIN_ID = "archival-edition"

REPOSITORY_URL = "https://github.com/mpilhlt/pte-plugins/tree/main/plugins/archival-edition"
PAGES_URL = "https://mpilhlt.github.io/pte-plugins/archival-edition"
SCHEMA_URL = f"{PAGES_URL}/schema/tei-archival.rng"
GUIDELINES_MARKDOWN_URL = f"{PAGES_URL}/guidelines.md"
GUIDELINES_HTML_URL = "https://github.com/mpilhlt/pte-plugins/blob/main/plugins/archival-edition/docs/guidelines.md"
# Schema URLs of documents created before the plugin moved to mpilhlt/pte-plugins
# (the former pte-edition-plugin repository and the cboulanger/pte-plugins fork);
# validated with the bundled schema as well
LEGACY_SCHEMA_URLS = (
    "https://cboulanger.github.io/pte-edition-plugin/schema/tei-archival.rng",
    "https://cboulanger.github.io/pte-plugins/archival-edition/schema/tei-archival.rng",
)

# publicationStmt/authority of generated documents (the project responsible for the edition)
AUTHORITY_CONFIG_KEY = "plugin.archival-edition.authority"
AUTHORITY_ENV_VAR = "ARCHIVAL_EDITION_AUTHORITY"
DEFAULT_AUTHORITY = "Unpublished archival edition"

# Pages read by the model when the form has no text layer (scanned form)
MAX_SCANNED_FORM_PAGES = 6

FORM_OPTIONS = {
    "variant_id": {
        "type": "string",
        "label": "Variant identifier",
        "description": "Variant of the archival edition schema",
        "required": False,
        "options": [VARIANT_ID],
    },
    "transcribe": {
        "type": "string",
        "label": "Transcribe pages",
        "description": "\"no\" builds the header and facsimile only, without calling the model for the photographs",
        "required": False,
        "options": ["yes", "no"],
    },
    "form_pages": {
        "type": "string",
        "label": "Form pages",
        "description": "Number of description form pages at the start of the PDF; leave empty to detect them",
        "required": False,
    },
}

# All pages of a PDF with an embedded description are photographs
EMBEDDED_OPTIONS = {k: v for k, v in FORM_OPTIONS.items() if k != "form_pages"}

NAVIGATION_XPATH = {
    VARIANT_ID: [
        {"value": "//tei:pb", "label": "&lt;pb&gt;"},
        {"value": "//tei:persName", "label": "&lt;persName&gt;"},
        {"value": "//tei:unclear", "label": "&lt;unclear&gt;"},
        {"value": "//tei:gap", "label": "&lt;gap&gt;"},
    ]
}

# Chips of the XML editor's visual mode: the elements allowed in a <div> (opener, dateline, salute, p, ab, list,
# closer, signed, postscript, ...), the inline transcription elements inside them, the items of lists and the
# alternatives grouped in <choice>/<subst> (abbr/expan, sic/corr, orig/reg). Empty elements (lb, pb, cb, milestone,
# gap, space, ptr) become clickable badges for their attributes and are not offered for tagging text; <desc> (inside
# <gap>) is not a chip, so <gap> counts as empty.
# ANNOTATION_TAG_EXPAND is processed in order, so a parent comes before the elements found inside it.
ANNOTATION_TAG_ROOT = "div"
ANNOTATION_TAG_EXCLUDE = {"desc"}
ANNOTATION_TAG_EXPAND = ["p", "opener", "closer", "list", "choice", "subst"]

ANNOTATION_GUIDES = [
    {"variant_ids": [VARIANT_ID], "category": "primary", "type": "markdown", "url": GUIDELINES_MARKDOWN_URL},
    {"variant_ids": [VARIANT_ID], "category": "primary", "type": "html", "url": GUIDELINES_HTML_URL},
]


def get_authority() -> str:
    """The responsible body recorded in publicationStmt/authority."""
    return str(get_config().get(AUTHORITY_CONFIG_KEY, default=DEFAULT_AUTHORITY) or DEFAULT_AUTHORITY)
