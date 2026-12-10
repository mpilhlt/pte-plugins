"""The archival description embedded in the XMP metadata of a PDF."""

from pathlib import Path

from fastapi_app.plugin_api import read_page_images, read_pdf_xmp, read_xmp

from .metadata import METADATA_FIELDS, entries_from_values


def read_pdf_description(pdf_path: str) -> dict[str, str]:
    """
    The form entries embedded in a PDF (field id -> entry as typed), empty if the PDF has none.

    Only the plugin's own properties (ae:, and dc: where a form field uses it) count; the core
    properties (dc:title, dc:creator, dc:date) alone do not make an archival description. The
    "Image files" entry comes from the images the editor recorded for the pages of a PDF built
    from images.
    """
    packet = read_pdf_xmp(pdf_path)
    if not packet:
        return {}
    entries = entries_from_values(read_xmp(packet, METADATA_FIELDS))
    if not entries:
        return {}
    pages = read_page_images(Path(pdf_path))
    if pages:
        entries["image_files"] = "; ".join(f"{page.image} = {page.label}" if page.label else page.image for page in pages)
    return entries
