"""The archival description embedded in the XMP metadata of a PDF."""

from fastapi_app.plugin_api import read_pdf_xmp, read_xmp

from .metadata import METADATA_FIELDS, entries_from_values


def read_pdf_description(pdf_path: str) -> dict[str, str]:
    """
    The form entries embedded in a PDF (field id -> entry as typed), empty if the PDF has none.

    Only the plugin's own properties (ae:, and dc: where a form field uses it) count; the core
    properties (dc:title, dc:creator, dc:date) alone do not make an archival description.
    """
    packet = read_pdf_xmp(pdf_path)
    if not packet:
        return {}
    return entries_from_values(read_xmp(packet, METADATA_FIELDS))
