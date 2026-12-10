"""
PDFs as the editor builds them from photographs ("Archival document from images…"): one page per
image, page labels, and the description in the XMP.
"""

import json
from pathlib import Path

import pymupdf

from fastapi_app.plugin_api import FieldValue, ImagePage, apply_metadata, build_pdf, normalize_values

from pte_plugin_archival_edition.metadata import METADATA_FIELDS, field_id

FIELDS = list(METADATA_FIELDS)
EXAMPLE_DIR = Path(__file__).resolve().parents[3] / "examples" / "schlote-letter-1906"


def dialog_values(entries: dict[str, str]) -> dict[str, FieldValue]:
    """The values the editor stores for form entries: sent by field id, normalized through the TEI mappings."""
    sent = {field_id(k): v for k, v in entries.items() if k != "image_files"}
    return normalize_values(sent, FIELDS)


def make_photographs(directory: Path, count: int) -> list[Path]:
    """Stand-ins for photographs: plain grey JPEGs IMG_0001.jpg, IMG_0002.jpg, ..."""
    paths = []
    for index in range(count):
        pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 400, 560), False)
        pixmap.clear_with(200 + index * 20)
        path = directory / f"IMG_{index + 1:04d}.jpg"
        path.write_bytes(pixmap.tobytes("jpg"))
        paths.append(path)
    return paths


def make_image_pdf(path: Path, values: dict[str, FieldValue], images: list[Path], labels: list[str]) -> None:
    """A PDF of the images with the page labels and the registry values in its XMP."""
    doc_id = str(values.get(field_id("doc_id")) or "doc")
    built = build_pdf([ImagePage(image, image.name) for image in images], doc_id, labels)
    path.write_bytes(apply_metadata(built.pdf, values, FIELDS))


def make_letter_pdf(path: Path, entries: dict[str, str]) -> None:
    """Two stand-in photographs labelled 1r and 1v with the description of the form entries."""
    make_image_pdf(path, dialog_values(entries), make_photographs(path.parent, 2), ["1r", "1v"])


def example_description() -> dict:
    """examples/schlote-letter-1906/description.json, the draft format of the upload dialog."""
    return json.loads((EXAMPLE_DIR / "description.json").read_text(encoding="utf-8"))


def make_example_pdf(path: Path) -> None:
    """The PDF the upload dialog makes from the example letter's draft and its three scans."""
    draft = example_description()
    values = normalize_values(draft["fields"], FIELDS)
    pages = draft["pages"]
    make_image_pdf(path, values, [EXAMPLE_DIR / page["file"] for page in pages], [page["label"] for page in pages])
