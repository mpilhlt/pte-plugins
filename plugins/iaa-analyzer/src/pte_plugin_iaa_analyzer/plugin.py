"""
Inter-Annotator Agreement Analyzer plugin.

This plugin computes inter-annotator agreement between all versions of a TEI
annotation variant for a PDF document by comparing element sequences within
the <text> element.
"""

import logging
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlencode

from lxml import etree

from fastapi_app.lib.i18n.catalog import read_catalog_file
from fastapi_app.lib.i18n.messages import ParamValue, render_english
from fastapi_app.plugin_api import Plugin, PluginContext

logger = logging.getLogger(__name__)

NAMESPACE = "plugin.iaa-analyzer"
"""Namespace of the plugin's catalogs (locales/<locale>.json)"""

_ENGLISH_CATALOG = Path(__file__).parent / "locales" / "en.json"


def text(key: str, **params: ParamValue) -> str:
    """The English message of a key of the plugin's catalog, for HTML that the page translates in the browser."""
    return render_english(f"{NAMESPACE}:{key}", params, read_catalog_file(_ENGLISH_CATALOG, NAMESPACE))


def marked(key: str, tag: str = "span", attrs: str = "") -> str:
    """An element with the English message of a key (without parameters), marked with data-i18n so that the page translates it."""
    full_key = f"{NAMESPACE}:{key}"
    return f'<{tag}{attrs} data-i18n="{full_key}">{_escape(text(key))}</{tag}>'


def _escape(value: str) -> str:
    """Escape HTML special characters."""
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;").replace("'", "&#x27;")

# Tags to ignore in element sequence comparison
IGNORE_TAGS = frozenset([
    # Add tags that should be skipped in comparison, e.g., 'pb', 'milestone'
])

# Attributes to ignore in element comparison
IGNORE_ATTRIBUTES = frozenset([
    'xml:id',  # Internal IDs vary between versions
    'xml:base',
    # Add other attributes that should be ignored
])


class IAAAnalyzerPlugin(Plugin):
    """
    Plugin that computes inter-annotator agreement for TEI annotation versions.
    """

    @property
    def metadata(self) -> dict[str, Any]:
        """Return plugin metadata."""
        return {
            "id": "iaa-analyzer",
            "name": "Inter-Annotator Agreement",
            "description": "Compute agreement between annotation versions by comparing element positions in <text>",
            "version": "1.0.0",
            "category": "document",
            "required_roles": ["user"],
            "endpoints": [
                {
                    "name": "compute_agreement",
                    "label": "Inter-annotator agreement",
                    "description": "Analyze agreement between all TEI versions for current PDF and variant",
                    "icon": "people",
                    "state_params": ["pdf", "variant"],
                },
            ],
        }

    def get_endpoints(self) -> dict[str, Callable]:
        """Return available endpoints."""
        return {
            "compute_agreement": self.compute_agreement,
        }

    async def compute_agreement(
        self, context: PluginContext, params: dict[str, Any]
    ) -> dict[str, Any]:
        """
        Show the inter-annotator agreement of all TEI versions of a PDF.

        Args:
            context: Plugin context
            params: Parameters including 'pdf' (PDF stable_id or file hash) and 'variant'

        Returns:
            outputUrl of the view page (route /view) with the pairwise agreement table, and the
            exportUrl of its CSV export
        """
        pdf_id = params.get("pdf") or ""
        variant_filter = params.get("variant") or ""
        query = urlencode({"pdf": pdf_id, "variant": variant_filter})
        result: dict[str, Any] = {
            "outputUrl": f"/api/plugins/iaa-analyzer/view?{query}",
            "pdf": pdf_id,  # Deprecated: kept for backward compatibility
            "variant": variant_filter or "all",
        }
        if pdf_id:
            result["exportUrl"] = f"/api/plugins/iaa-analyzer/export?{query}"
        return result

    def analyze(self, pdf_id: str, variant_filter: str | None) -> tuple[list[dict[str, Any]], str | None, dict[str, ParamValue]]:
        """
        Compute the pairwise agreement of the TEI versions of a PDF.

        Args:
            pdf_id: PDF stable_id or file hash
            variant_filter: Variant of the versions to compare; all versions if empty or "all"

        Returns:
            (comparisons, None, {}) or, if there is nothing to compare, ([], key of the reason in
            the plugin's catalog, its parameters)
        """
        if not pdf_id:
            return [], "no_pdf", {}

        from fastapi_app.lib.core.dependencies import get_db, get_file_storage
        from fastapi_app.lib.repository.file_repository import FileRepository

        try:
            db = get_db()
            file_repo = FileRepository(db)
            file_storage = get_file_storage()

            # Get doc_id from the PDF's stable_id or file hash
            doc_id = file_repo.get_doc_id_by_file_id(pdf_id)
            if not doc_id:
                return [], "pdf_not_found", {}

            # Get all TEI files for this document
            all_files = file_repo.get_files_by_doc_id(doc_id)
            tei_files = [f for f in all_files if f.file_type == "tei"]

            # Filter by variant if specified (and not "all" or empty)
            if variant_filter and variant_filter not in ("all", ""):
                tei_files = [
                    f
                    for f in tei_files
                    if getattr(f, "variant", None) == variant_filter
                ]

            if len(tei_files) < 2:
                return [], "too_few_versions", {"count": len(tei_files)}

            # Extract metadata and element sequences
            versions = []
            for file_metadata in tei_files:
                try:
                    content_bytes = file_storage.read_file(file_metadata.id, "tei")
                    if not content_bytes:
                        logger.warning(f"Empty content for file {file_metadata.id}")
                        continue

                    xml_content = content_bytes.decode("utf-8")
                    metadata = self._extract_metadata(xml_content, file_metadata)
                    elements = self._extract_element_sequence(xml_content)

                    versions.append(
                        {
                            "file_id": file_metadata.id,
                            "metadata": metadata,
                            "elements": elements,
                        }
                    )
                except Exception as e:
                    logger.error(f"Failed to parse TEI file {file_metadata.id}: {e}")
                    continue

            if len(versions) < 2:
                return [], "too_few_valid_versions", {"count": len(versions)}

            return self._compute_pairwise_agreements(versions), None, {}

        except Exception as e:
            logger.error(
                f"Failed to analyze inter-annotator agreement for PDF {pdf_id}: {e}"
            )
            return [], "analysis_failed", {"error": str(e)}

    def _extract_metadata(
        self, xml_content: str, file_metadata: Any
    ) -> dict[str, Any]:
        """
        Extract document title and annotator from TEI header.

        Args:
            xml_content: TEI XML content as string
            file_metadata: File metadata object

        Returns:
            Dictionary with title, annotator, annotator_id, and stable_id
        """
        try:
            from fastapi_app.lib.utils.tei_utils import extract_tei_metadata, get_annotator_name

            root = etree.fromstring(xml_content.encode("utf-8"))

            # Use existing utility to extract metadata
            tei_metadata = extract_tei_metadata(root)

            # Get title - prefer edition_title, fallback to title
            title = tei_metadata.get("edition_title") or tei_metadata.get(
                "title", "Untitled"
            )

            # Extract last annotator from revisionDesc
            ns = {"tei": "http://www.tei-c.org/ns/1.0"}
            last_change_elem = root.find(
                ".//tei:teiHeader/tei:revisionDesc/tei:change[last()]", ns
            )
            annotator = "Unknown"
            annotator_id = ""
            if last_change_elem is not None:
                who_attr = last_change_elem.get("who", "")
                annotator_id = who_attr.lstrip("#")
                annotator = get_annotator_name(root, who_attr)

            return {
                "title": title.strip() if title else "Untitled",
                "annotator": annotator.strip() if annotator else "Unknown",
                "annotator_id": annotator_id,
                "stable_id": file_metadata.stable_id,
            }

        except Exception as e:
            logger.error(f"Error extracting metadata: {e}")
            return {
                "title": "Error",
                "annotator": "Unknown",
                "annotator_id": "",
                "stable_id": file_metadata.stable_id,
            }

    def _extract_element_sequence(self, xml_content: str) -> list[dict[str, Any]]:
        """
        Extract flattened sequence of element tokens from <text> element.

        Args:
            xml_content: TEI XML content as string

        Returns:
            List of element tokens with tag, text, tail, and attributes
        """
        try:
            root = etree.fromstring(xml_content.encode("utf-8"))

            ns = {"tei": "http://www.tei-c.org/ns/1.0"}
            text_elem = root.find(".//tei:text", ns)

            if text_elem is None:
                logger.warning("No <text> element found in TEI document")
                return []

            sequence = []
            # Traverse all descendants in document order
            for elem in text_elem.iter():
                if elem == text_elem:
                    continue  # Skip the <text> element itself

                # Skip non-element nodes (comments, processing instructions, etc.)
                if not isinstance(elem.tag, str):
                    continue

                # Extract tag name without namespace
                tag = etree.QName(elem).localname

                # Skip ignored tags
                if tag in IGNORE_TAGS:
                    continue

                # Normalize text and tail
                text = self._normalize_text(elem.text)
                tail = self._normalize_text(elem.tail)

                # Extract ALL attributes except ignored ones
                attrs = {}
                for attr_name, attr_value in elem.attrib.items():
                    # Handle namespaced attributes
                    if '}' in attr_name:
                        # Extract local name from {namespace}localname format
                        ns_uri, local = attr_name.split('}')
                        # Convert to prefix:local format for common namespaces
                        if 'www.w3.org/XML' in ns_uri:
                            full_name = f'xml:{local}'
                        else:
                            full_name = local
                    else:
                        full_name = attr_name

                    # Skip ignored attributes
                    if full_name not in IGNORE_ATTRIBUTES:
                        attrs[full_name] = attr_value

                sequence.append(
                    {"tag": tag, "text": text, "tail": tail, "attrs": attrs}
                )

            return sequence

        except Exception as e:
            logger.error(f"Error extracting element sequence: {e}")
            return []

    def _normalize_text(self, text: str | None) -> str | None:
        """
        Normalize text content: strip, collapse whitespace, return None if empty.

        Args:
            text: Text content to normalize

        Returns:
            Normalized text or None
        """
        if not text:
            return None
        normalized = " ".join(text.split())
        return normalized if normalized else None

    def _compute_pairwise_agreements(
        self, versions: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """
        Compute agreement for all version pairs.

        Args:
            versions: List of version dictionaries with metadata and elements

        Returns:
            List of comparison dictionaries with agreement statistics
        """
        comparisons = []

        for i in range(len(versions)):
            for j in range(i + 1, len(versions)):
                v1 = versions[i]
                v2 = versions[j]

                matches = self._count_matches(v1["elements"], v2["elements"])
                total = max(len(v1["elements"]), len(v2["elements"]))
                agreement = (matches / total * 100) if total > 0 else 0

                comparisons.append(
                    {
                        "version1": v1["metadata"],
                        "version2": v2["metadata"],
                        "matches": matches,
                        "total": total,
                        "v1_count": len(v1["elements"]),
                        "v2_count": len(v2["elements"]),
                        "agreement": round(agreement, 2),
                    }
                )

        return comparisons

    def _count_matches(
        self, seq1: list[dict[str, Any]], seq2: list[dict[str, Any]]
    ) -> int:
        """
        Count matching element tokens at same positions.

        Args:
            seq1: First element sequence
            seq2: Second element sequence

        Returns:
            Number of matching elements
        """
        matches = 0
        min_len = min(len(seq1), len(seq2))

        for i in range(min_len):
            elem1 = seq1[i]
            elem2 = seq2[i]

            # Elements match if tag, text, tail, and relevant attributes all match
            if (
                elem1["tag"] == elem2["tag"]
                and elem1["text"] == elem2["text"]
                and elem1["tail"] == elem2["tail"]
                and elem1["attrs"] == elem2["attrs"]
            ):
                matches += 1

        return matches

    def _generate_html_table(self, comparisons: list[dict[str, Any]]) -> str:
        """
        Generate HTML table from comparison results.

        Args:
            comparisons: List of comparison dictionaries

        Returns:
            HTML table as string
        """
        if not comparisons:
            return marked("no_comparisons", "p")

        # Build header row
        th = "border: 1px solid #ddd; padding: 8px; font-size: 0.9em;"
        header_cells = [
            marked("columns.version1", "th", f' style="{th} text-align: left;"'),
            marked("columns.annotator1", "th", f' style="{th} text-align: left; width: 120px;"'),
            marked("columns.elements", "th", f' style="{th} text-align: center; width: 60px;"'),
            marked("columns.version2", "th", f' style="{th} text-align: left;"'),
            marked("columns.annotator2", "th", f' style="{th} text-align: left; width: 120px;"'),
            marked("columns.elements", "th", f' style="{th} text-align: center; width: 60px;"'),
            marked("columns.matches", "th", f' style="{th} text-align: center; width: 60px;"'),
            marked("columns.agreement", "th", f' style="{th} text-align: center; width: 80px;"'),
            marked("columns.details", "th", f' style="{th} text-align: center; width: 80px;"'),
        ]

        html_parts = [
            '<table style="width: 100%; border-collapse: collapse; font-size: 0.9em;">',
            "<thead>",
            '<tr style="background-color: #f5f5f5;">',
            *header_cells,
            "</tr>",
            "</thead>",
            "<tbody>",
        ]

        for comp in comparisons:
            v1 = comp["version1"]
            v2 = comp["version2"]

            # Color code agreement percentage
            agreement_pct = comp["agreement"]
            if agreement_pct >= 80:
                color = "#d4edda"  # Green
            elif agreement_pct >= 60:
                color = "#fff3cd"  # Yellow
            else:
                color = "#f8d7da"  # Red

            # Create clickable links for document titles and diff
            v1_title_link = f'<a href="#" onclick="sandbox.openDocument(\'{v1["stable_id"]}\'); return false;" style="color: #0066cc; text-decoration: underline;">{self._escape_html(v1["title"])}</a>'
            v2_title_link = f'<a href="#" onclick="sandbox.openDocument(\'{v2["stable_id"]}\'); return false;" style="color: #0066cc; text-decoration: underline;">{self._escape_html(v2["title"])}</a>'
            diff_link = f'<a href="#" onclick="sandbox.openDiff(\'{v1["stable_id"]}\', \'{v2["stable_id"]}\'); return false;" style="color: #0066cc; text-decoration: underline;">{comp["matches"]}/{comp["total"]}</a>'

            # Create link to standalone diff viewer
            diff_url = f'/api/plugins/iaa-analyzer/diff?stable_id1={v1["stable_id"]}&stable_id2={v2["stable_id"]}'
            view_diff_link = marked("view_diff", "a", f' href="#" onclick="event.preventDefault(); sandbox.openControlledWindow(\'{diff_url}\'); return false;" style="color: #0066cc; text-decoration: underline;"')

            row_cells = [
                f'<td style="border: 1px solid #ddd; padding: 8px; font-size: 0.9em;">{v1_title_link}</td>',
                f'<td style="border: 1px solid #ddd; padding: 8px; font-size: 0.9em;">{self._escape_html(v1["annotator"])}</td>',
                f'<td style="border: 1px solid #ddd; padding: 8px; text-align: center; font-size: 0.9em;">{comp["v1_count"]}</td>',
                f'<td style="border: 1px solid #ddd; padding: 8px; font-size: 0.9em;">{v2_title_link}</td>',
                f'<td style="border: 1px solid #ddd; padding: 8px; font-size: 0.9em;">{self._escape_html(v2["annotator"])}</td>',
                f'<td style="border: 1px solid #ddd; padding: 8px; text-align: center; font-size: 0.9em;">{comp["v2_count"]}</td>',
                f'<td style="border: 1px solid #ddd; padding: 8px; text-align: center; font-size: 0.9em;">{diff_link}</td>',
                f'<td style="border: 1px solid #ddd; padding: 8px; text-align: center; font-size: 0.9em; background-color: {color};">{agreement_pct}%</td>',
                f'<td style="border: 1px solid #ddd; padding: 8px; text-align: center; font-size: 0.9em;">{view_diff_link}</td>',
            ]

            html_parts.extend(
                [
                    "<tr>",
                    *row_cells,
                    "</tr>",
                ]
            )

        html_parts.extend(
            [
                "</tbody>",
                "</table>",
            ]
        )

        return "".join(html_parts)

    def _escape_html(self, text: str) -> str:
        """
        Escape HTML special characters.

        Args:
            text: Text to escape

        Returns:
            Escaped text
        """
        if not text:
            return ""
        return (
            text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
            .replace("'", "&#x27;")
        )
