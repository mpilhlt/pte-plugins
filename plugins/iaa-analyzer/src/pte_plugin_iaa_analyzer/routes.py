"""
Custom routes for Inter-Annotator Agreement Analyzer plugin.
"""

import csv
import json
import logging
from io import StringIO
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from lxml import etree

from fastapi_app.lib.core.dependencies import (
    get_db,
    get_file_storage,
)
from fastapi_app.lib.i18n.messages import user_error, user_message
from fastapi_app.plugin_api import FileRepository, require_authenticated_user
from pte_plugin_iaa_analyzer.diff_utils import (
    escape_html,
    find_element_line_offset,
    preprocess_for_diff,
    serialize_with_linebreaks,
)
from pte_plugin_iaa_analyzer.plugin import NAMESPACE, marked, text

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/plugins/iaa-analyzer", tags=["plugins"]
)

# Load diff viewer assets
_PLUGIN_DIR = Path(__file__).parent
_DIFF_VIEWER_JS = (_PLUGIN_DIR / "diff-viewer.js").read_text(encoding="utf-8")
_DIFF_VIEWER_CSS = (_PLUGIN_DIR / "diff-viewer.css").read_text(encoding="utf-8")
_THIRD_PARTY_URL = "/api/plugins/iaa-analyzer/static/third-party"
"""URL of static/third-party/: the diff (5.2.0, BSD-3-Clause) and Prism.js (1.30.0, MIT) files of the diff viewer, shipped with the plugin so that it works without access to public CDNs."""


@router.get("/export")
async def export_csv(
    pdf: str = Query(..., description="PDF stable_id or file hash"),
    variant: str = Query("all", description="Model variant filter"),
):
    """
    Export inter-annotator agreement results as CSV file.

    Args:
        pdf: PDF stable_id or file hash
        variant: Model variant filter (or 'all')

    Returns:
        CSV file download
    """
    from pte_plugin_iaa_analyzer.plugin import IAAAnalyzerPlugin

    try:
        comparisons, reason, params = IAAAnalyzerPlugin().analyze(pdf, variant)
        if reason:
            raise user_error(500 if reason == "analysis_failed" else 404, f"{NAMESPACE}:{reason}", **params)

        # Generate CSV
        output = StringIO()
        writer = csv.writer(output)

        # Write header
        header = [
            "Version 1",
            "Stable ID 1",
            "Annotator ID 1",
            "Annotator Name 1",
            "Elements 1",
            "Version 2",
            "Stable ID 2",
            "Annotator ID 2",
            "Annotator Name 2",
            "Elements 2",
            "Matches",
            "Total",
            "Agreement (%)",
        ]
        writer.writerow(header)

        # Write data rows
        for comp in comparisons:
            v1 = comp["version1"]
            v2 = comp["version2"]
            row = [
                v1["title"],
                v1["stable_id"],
                v1.get("annotator_id", ""),
                v1["annotator"],
                comp["v1_count"],
                v2["title"],
                v2["stable_id"],
                v2.get("annotator_id", ""),
                v2["annotator"],
                comp["v2_count"],
                comp["matches"],
                comp["total"],
                comp["agreement"],
            ]
            writer.writerow(row)

        # Get CSV content
        csv_content = output.getvalue()
        output.close()

        # Generate filename
        filename = f"iaa_agreement_{pdf[:8]}.csv"

        # Return StreamingResponse for file download
        return StreamingResponse(
            iter([csv_content]),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(
            f"Failed to export inter-annotator agreement for PDF {pdf}: {e}"
        )
        raise HTTPException(status_code=500, detail=str(e))


VIEW_CSS = """
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif; margin: 16px; }
"""


@router.get("/view", response_class=HTMLResponse)
async def view_agreement(
    pdf: str = Query("", description="PDF stable_id or file hash"),
    variant: str = Query("", description="Variant filter (or 'all')"),
    user: dict[str, Any] = Depends(require_authenticated_user),
) -> HTMLResponse:
    """
    The pairwise agreement of the TEI versions of a PDF as an HTML page, shown in the plugin dialog
    (outputUrl of the compute_agreement endpoint). Its texts are marked for translation in the browser.

    Args:
        pdf: PDF stable_id or file hash
        variant: Variant filter (or 'all')
        user: Authenticated user

    Returns:
        HTML page with the agreement table, or the reason why there is nothing to compare
    """
    from fastapi_app.lib.plugins.plugin_tools import generate_sandbox_client_script
    from pte_plugin_iaa_analyzer.plugin import IAAAnalyzerPlugin

    plugin = IAAAnalyzerPlugin()
    comparisons, reason, params = plugin.analyze(pdf, variant)
    if reason:
        message = user_message(f"{NAMESPACE}:{reason}", params)
        content = f"<p data-message=\"{escape_html(message.model_dump_json())}\">{escape_html(message.message)}</p>"
    else:
        content = plugin._generate_html_table(comparisons)

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{escape_html(text("metadata.name"))}</title>
    <script>{generate_sandbox_client_script()}</script>
    <style>{VIEW_CSS}</style>
</head>
<body>
    {content}
    <script>
        // a message with parameters: the reason why there is nothing to compare
        pteI18n.ready.then(function () {{
            document.querySelectorAll('[data-message]').forEach(function (element) {{
                element.textContent = pteI18n.translateServerMessage(JSON.parse(element.dataset.message));
            }});
        }});
    </script>
</body>
</html>"""
    return HTMLResponse(content=html)


def _generate_diff_html(
    title1: str,
    title2: str,
    xml1_original: str,
    xml2_original: str,
    xml1_preprocessed: str,
    xml2_preprocessed: str,
    line_mapping1: dict[int, int],
    line_mapping2: dict[int, int],
    line_offset1: int,
    line_offset2: int,
    stable_id1: str,
    stable_id2: str,
) -> str:
    """Generate standalone HTML page with side-by-side XML diff showing only differences.

    Args:
        title1: Title of first document
        title2: Title of second document
        xml1_original: Original XML of first document (for display)
        xml2_original: Original XML of second document (for display)
        xml1_preprocessed: Preprocessed XML of first document (for diff computation)
        xml2_preprocessed: Preprocessed XML of second document (for diff computation)
        line_mapping1: Mapping from preprocessed line numbers to original line numbers (doc 1)
        line_mapping2: Mapping from preprocessed line numbers to original line numbers (doc 2)
        line_offset1: Line number offset of content element in full document 1
        line_offset2: Line number offset of content element in full document 2
        stable_id1: Stable ID of first document
        stable_id2: Stable ID of second document

    Returns:
        HTML string with embedded diff viewer
    """
    from fastapi_app.lib.plugins.plugin_tools import generate_sandbox_client_script

    # Escape XML for embedding in JavaScript
    xml1_original_escaped = json.dumps(xml1_original)
    xml2_original_escaped = json.dumps(xml2_original)
    xml1_preprocessed_escaped = json.dumps(xml1_preprocessed)
    xml2_preprocessed_escaped = json.dumps(xml2_preprocessed)
    line_mapping1_escaped = json.dumps(line_mapping1)
    line_mapping2_escaped = json.dumps(line_mapping2)

    # Get sandbox client script
    sandbox_script = generate_sandbox_client_script()

    # A missing title is shown as "Document 1" or "Document 2", which the page translates
    title1_html = f"<span>{escape_html(title1)}</span>" if title1 else marked("diff.document1")
    title2_html = f"<span>{escape_html(title2)}</span>" if title2 else marked("diff.document2")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{escape_html(text("diff.title", title1=title1 or text("diff.document1"), title2=title2 or text("diff.document2")))}</title>

    <!-- Sandbox client for parent window communication -->
    <script>{sandbox_script}</script>

    <!-- diff and Prism.js, shipped with the plugin (static/third-party/) -->
    <script src="{_THIRD_PARTY_URL}/diff.min.js"></script>
    <link href="{_THIRD_PARTY_URL}/prism.min.css" rel="stylesheet" />
    <script src="{_THIRD_PARTY_URL}/prism-core.min.js"></script>
    <script src="{_THIRD_PARTY_URL}/prism-markup.min.js"></script>

    <!-- Diff viewer styles -->
    <style>
{_DIFF_VIEWER_CSS}
    </style>
</head>
<body>
    <div class="header">
        {marked("diff.heading", "h1")}
        <div class="titles">
            {title1_html}
            {title2_html}
        </div>
        <div class="controls">
            {marked("diff.all_differences", "span", ' class="toggle-label"')}
            <label class="toggle-switch">
                <input type="checkbox" id="semanticToggle">
                <span class="toggle-slider"></span>
            </label>
            {marked("diff.semantic_differences", "span", ' class="toggle-label"')}
        </div>
        <div class="summary" id="summary"></div>
    </div>

    <div id="diffResults"></div>

    <!-- Diff viewer logic -->
    <script>
{_DIFF_VIEWER_JS}
    </script>

    <!-- Initialize diff viewer with data, once the texts are translated -->
    <script>
        pteI18n.ready.then(function () {{
        var titles = document.querySelectorAll('.titles span');
        document.title = pteI18n.t('plugin.iaa-analyzer:diff.title', {{ title1: titles[0].textContent, title2: titles[1].textContent }});
        initDiffViewer({{
            xml1Original: {xml1_original_escaped},
            xml2Original: {xml2_original_escaped},
            xml1Preprocessed: {xml1_preprocessed_escaped},
            xml2Preprocessed: {xml2_preprocessed_escaped},
            lineMapping1: {line_mapping1_escaped},
            lineMapping2: {line_mapping2_escaped},
            lineOffset1: {line_offset1},
            lineOffset2: {line_offset2},
            stableId1: {json.dumps(stable_id1)},
            stableId2: {json.dumps(stable_id2)}
        }});
        }});
    </script>
</body>
</html>
    """


@router.get("/diff")
async def show_diff(
    stable_id1: str = Query(..., description="First document stable ID"),
    stable_id2: str = Query(..., description="Second document stable ID"),
    content_xpath: str = Query(".//tei:text", description="XPath to content element to compare"),
    db=Depends(get_db),
    user: dict[str, Any] = Depends(require_authenticated_user),
):
    """
    Render standalone side-by-side XML diff page showing only differences.

    Args:
        stable_id1: First document stable ID
        stable_id2: Second document stable ID
        content_xpath: XPath expression to select content element (default: ".//tei:text")
        user: Authenticated user
        db: Database session

    Returns:
        HTML page with diff viewer
    """
    from fastapi_app.lib.utils.tei_utils import extract_tei_metadata
    from pte_plugin_iaa_analyzer.plugin import (
        IGNORE_ATTRIBUTES,
        IGNORE_TAGS,
    )

    # Fetch both documents
    file_repo = FileRepository(db)
    file_storage = get_file_storage()

    file1 = file_repo.get_file_by_stable_id(stable_id1)
    file2 = file_repo.get_file_by_stable_id(stable_id2)

    if not file1 or not file2:
        raise user_error(404, "plugin.iaa-analyzer:documents_not_found")

    # No collection-level access control - this is a read-only operation
    # with unguessable stable IDs (user already authenticated)

    # Read XML content
    try:
        xml1 = file_storage.read_file(file1.id, "tei").decode("utf-8")
        xml2 = file_storage.read_file(file2.id, "tei").decode("utf-8")
    except Exception as e:
        logger.error(f"Failed to read TEI files: {e}")
        raise user_error(500, "plugin.iaa-analyzer:read_failed")

    # Extract metadata for headers
    try:
        root1 = etree.fromstring(xml1.encode("utf-8"))
        root2 = etree.fromstring(xml2.encode("utf-8"))

        meta1 = extract_tei_metadata(root1)
        meta2 = extract_tei_metadata(root2)

        title1 = meta1.get("edition_title") or meta1.get("title", "")
        title2 = meta2.get("edition_title") or meta2.get("title", "")
    except Exception as e:
        logger.error(f"Failed to extract metadata: {e}")
        title1 = ""
        title2 = ""

    # Extract content element for comparison using XPath
    try:
        ns = {"tei": "http://www.tei-c.org/ns/1.0"}

        # Use the provided XPath to find content elements
        content1_elem = root1.find(content_xpath, ns)
        content2_elem = root2.find(content_xpath, ns)

        if content1_elem is None or content2_elem is None:
            raise user_error(400, "plugin.iaa-analyzer:missing_element", xpath=content_xpath)

        # Find line offset of content element in full document
        content1_line_offset = find_element_line_offset(xml1, content1_elem)
        content2_line_offset = find_element_line_offset(xml2, content2_elem)

        # Serialize original content (for "all differences" mode)
        content1_xml_original = etree.tostring(
            content1_elem, encoding="unicode", pretty_print=True
        )
        content2_xml_original = etree.tostring(
            content2_elem, encoding="unicode", pretty_print=True
        )

        # Preprocess: remove ignored elements and attributes
        # Inject line markers for semantic mode (to preserve line numbers for click handlers)
        content1_preprocessed = preprocess_for_diff(
            content1_elem, IGNORE_TAGS, IGNORE_ATTRIBUTES, inject_line_markers=True
        )
        content2_preprocessed = preprocess_for_diff(
            content2_elem, IGNORE_TAGS, IGNORE_ATTRIBUTES, inject_line_markers=True
        )

        # Serialize preprocessed content (for "semantic differences" mode)
        # Use custom serialization that adds linebreaks without reordering
        content1_xml_preprocessed = serialize_with_linebreaks(content1_preprocessed)
        content2_xml_preprocessed = serialize_with_linebreaks(content2_preprocessed)

        # Line mapping not needed - semantic mode uses data-line attributes
        line_mapping1 = {}
        line_mapping2 = {}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to process XML for diff: {e}")
        raise user_error(500, "plugin.iaa-analyzer:diff_failed")

    # Render HTML page with embedded XML
    html = _generate_diff_html(
        title1, title2,
        content1_xml_original, content2_xml_original,
        content1_xml_preprocessed, content2_xml_preprocessed,
        line_mapping1, line_mapping2,
        content1_line_offset, content2_line_offset,
        stable_id1, stable_id2
    )

    return Response(content=html, media_type="text/html")
