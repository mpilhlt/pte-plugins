"""
The metadata fields of the archival-edition variant, registered with the editor's metadata registry.

- One field `archival.<id>` per field of the Document Description Form (fields.py), with its TEI
  mapping (tei_mapping.py) and XMP property: Dublin Core where it fits, else the plugin's namespace.
  The value is the entry as typed in the form, lists as lists of entries.
- Overrides of the core fields `core.title`, `core.authors` and `core.date`, so that the file list
  shows the title (or supplied title), the authors and the date of creation of archival documents.
  They carry the Dublin Core properties dc:title, dc:creator and dc:date of the PDF's XMP.

The same definitions drive the upload form, the header editor, the XMP of PDFs made from images
and the "Document metadata" section of the PDF information dialog.
"""

from typing import Optional, Sequence

from lxml import etree

from fastapi_app.plugin_api import FieldValue, MetadataField, PersonName, XmpProperty

from .fields import FORM_FIELDS, SECTIONS, FormField, xmp_property
from .tei_mapping import MAPPINGS, Step, Tree, as_text, parse_path, text_of
from .values import parse_date, parse_image_files, parse_names, parse_value

FIELD_PREFIX = "archival."
DC = "http://purl.org/dc/elements/1.1/"

# Dublin Core properties carried by the core overrides instead of the form fields
CORE_DC = {"title", "creator", "date"}


def field_id(form_id: str) -> str:
    """Registry id of a form field: archival.<id>."""
    return f"{FIELD_PREFIX}{form_id}"


def form_id(registry_id: str) -> str:
    """Form field id of a registry id."""
    return registry_id.removeprefix(FIELD_PREFIX)


class FacsimileMapping:
    """
    The image files and page labels (form field "Image files"): facsimile/surface/@n and graphic/@url.

    Outside the header; the extractor builds the facsimile, so writing does nothing and the header
    editor shows the value read-only.
    """

    def read(self, tei_root: etree._Element) -> Optional[FieldValue]:
        tree = Tree(tei_root)
        facsimile = tei_root.find(tree.q("facsimile")) if etree.QName(tei_root).localname == "TEI" else None
        if facsimile is None:
            return None
        entries = []
        for surface in facsimile.iter(tree.q("surface")):
            graphic = surface.find(tree.q("graphic"))
            url = graphic.get("url", "") if graphic is not None else ""
            label = surface.get("n", "")
            entries.append(f"{url} = {label}" if url and label else url or label)
        return [e for e in entries if e] or None

    def write(self, tei_root: etree._Element, value: Optional[FieldValue]) -> None:
        return None

    def is_structured(self, tei_root: etree._Element) -> bool:
        return True

    def locate(self, tei_root: etree._Element) -> list[etree._Element]:
        tree = Tree(tei_root)
        facsimile = tei_root.find(tree.q("facsimile")) if etree.QName(tei_root).localname == "TEI" else None
        return [facsimile] if facsimile is not None else []


def _core_title_paths() -> tuple[tuple[Step, ...], tuple[Step, ...]]:
    return (parse_path('fileDesc/titleStmt/title[@level="a"][not(@type)]'), parse_path('fileDesc/titleStmt/title[@level="a"][@type="supplied"]'))


class CoreTitleMapping:
    """core.title: the title of the document, else its supplied (descriptive) title."""

    def _elem(self, tree: Tree) -> Optional[etree._Element]:
        for steps in _core_title_paths():
            elem = tree.find(steps)
            if elem is not None and text_of(elem):
                return elem
        return None

    def read(self, tei_root: etree._Element) -> Optional[FieldValue]:
        elem = self._elem(Tree(tei_root))
        return parse_value(text_of(elem)).text or None if elem is not None else None

    def write(self, tei_root: etree._Element, value: Optional[FieldValue]) -> None:
        tree = Tree(tei_root)
        text = as_text(value)
        if (self.read(tei_root) or "") == text:
            return
        elem = self._elem(tree)
        # change the element that holds the title now; a new title is a supplied one
        mapping = MAPPINGS["supplied_title"] if elem is None or elem.get("type") == "supplied" else MAPPINGS["title"]
        mapping.write(tei_root, text)

    def is_structured(self, tei_root: etree._Element) -> bool:
        return MAPPINGS["title"].is_structured(tei_root) or MAPPINGS["supplied_title"].is_structured(tei_root)

    def locate(self, tei_root: etree._Element) -> list[etree._Element]:
        elem = self._elem(Tree(tei_root))
        return [elem] if elem is not None else []


class CoreAuthorsMapping:
    """core.authors: the persons among the authors as names (organisations and "Unknown" left out)."""

    mapping = MAPPINGS["authors"]

    def read(self, tei_root: etree._Element) -> Optional[FieldValue]:
        names: list[PersonName] = []
        for entry in self.mapping.read(tei_root) or []:
            for name in parse_names(entry, person=True):
                if name.text.lower() == "unknown":
                    continue
                person: PersonName = {"family": name.surname} if name.surname else {}
                if name.forename:
                    person["given"] = name.forename
                if person:
                    names.append(person)
        return names or None

    def write(self, tei_root: etree._Element, value: Optional[FieldValue]) -> None:
        if _names_key(self.read(tei_root)) == _names_key(value):
            return
        entries = []
        for name in value or []:
            if isinstance(name, dict):
                entries.append(", ".join(p for p in (name.get("family", ""), name.get("given", "")) if p))
            elif str(name).strip():
                entries.append(str(name).strip())
        self.mapping.write(tei_root, entries)

    def is_structured(self, tei_root: etree._Element) -> bool:
        return self.mapping.is_structured(tei_root)

    def locate(self, tei_root: etree._Element) -> list[etree._Element]:
        return self.mapping.locate(tei_root)


def _names_key(value: Optional[FieldValue]) -> list[tuple[str, str]]:
    """Comparable form of a list of names."""
    return [(n.get("family", ""), n.get("given", "")) if isinstance(n, dict) else (str(n), "") for n in value or []]


class CoreDateMapping:
    """core.date: the date of creation for the file list, @when (or the start of a range), else the text."""

    mapping = MAPPINGS["date"]

    def read(self, tei_root: etree._Element) -> Optional[FieldValue]:
        entry = as_text(self.mapping.read(tei_root))
        date = parse_date(entry)
        if date is None:
            return None
        return date.attrs.get("when") or date.attrs.get("notBefore") or date.text

    def write(self, tei_root: etree._Element, value: Optional[FieldValue]) -> None:
        if (self.read(tei_root) or "") == as_text(value):
            return
        self.mapping.write(tei_root, as_text(value))

    def is_structured(self, tei_root: etree._Element) -> bool:
        return self.mapping.is_structured(tei_root)

    def locate(self, tei_root: etree._Element) -> list[etree._Element]:
        return self.mapping.locate(tei_root)


def _xmp(field: FormField) -> Optional[XmpProperty]:
    namespace, prefix, name = xmp_property(field)
    if namespace == DC and name in CORE_DC:
        # dc:title/creator/date belong to the core overrides; the form entry goes to ae:<id>
        namespace, prefix, name = xmp_property(FormField(field.id, field.label, field.part))
    value_type = field.xmp_type if namespace == DC or field.repeatable else "Text"
    if namespace != DC and value_type == "LangAlt":
        value_type = "Text"
    if field.id == "image_files":
        name, value_type = "pages", "Seq"
    return XmpProperty(namespace, prefix, name, value_type)  # type: ignore[arg-type]


def build_fields() -> list[MetadataField]:
    """The registry fields of the archival-edition variant: the form fields and the core overrides."""
    section_order = list(SECTIONS)
    result: list[MetadataField] = [
        MetadataField(
            id="core.title", label="Title", role="title", section=SECTIONS["A1"], order=1,
            tei=CoreTitleMapping(), xmp=XmpProperty(DC, "dc", "title", "LangAlt"),
            help="The title of the document, else its descriptive title (shown in the file list).",
        ),
        MetadataField(
            id="core.authors", label="Authors (persons)", role="authors", kind="names", repeatable=True,
            section=SECTIONS["A1"], order=2, tei=CoreAuthorsMapping(), xmp=XmpProperty(DC, "dc", "creator", "Seq"),
            help="The persons among the authors (shown in the file list).",
        ),
        MetadataField(
            id="core.date", label="Date (normalized)", role="date", kind="date", section=SECTIONS["A3"], order=301,
            tei=CoreDateMapping(), xmp=XmpProperty(DC, "dc", "date", "Seq"),
            help="The date of creation as YYYY-MM-DD, YYYY-MM or YYYY (shown in the file list).",
        ),
    ]
    for index, field in enumerate(FORM_FIELDS):
        tei = FacsimileMapping() if field.id == "image_files" else MAPPINGS[field.id]
        result.append(MetadataField(
            id=field_id(field.id),
            label=field.label,
            tei=tei,  # type: ignore[arg-type]
            kind=field.kind,  # type: ignore[arg-type]
            help=field.help,
            section=SECTIONS[field.section],
            order=(section_order.index(field.section) + 1) * 100 + index,
            required=field.required,
            repeatable=field.repeatable or field.id == "image_files",
            xmp=_xmp(field),
            choices=field.choices,
        ))
    return result


METADATA_FIELDS: tuple[MetadataField, ...] = tuple(build_fields())


def form_values(entries: dict[str, str], fields: Sequence[MetadataField] = METADATA_FIELDS) -> dict[str, FieldValue]:
    """
    Registry values (archival.<id> and the core overrides) for form entries (field id -> entry as typed),
    e.g. for the XMP of a PDF made from images.
    """
    from .header_builder import build_scaffold_header

    header, _ = build_scaffold_header(entries, "f", "")
    tei = etree.Element("TEI")
    tei.append(header)
    values: dict[str, FieldValue] = {}
    for field in fields:
        if field.id == field_id("image_files"):
            pages = [f"{name} = {label}" if label else name for name, label in parse_image_files(entries.get("image_files"))]
            if pages:
                values[field.id] = pages
            continue
        value = field.tei.read(tei)
        if value:
            values[field.id] = value
    return values


def entries_from_values(values: dict[str, FieldValue]) -> dict[str, str]:
    """Form entries (field id -> entry as typed) from registry values, e.g. read from the XMP of a PDF."""
    entries: dict[str, str] = {}
    for key, value in values.items():
        if key.startswith(FIELD_PREFIX):
            text = as_text(value)
            if text:
                entries[form_id(key)] = text
    return entries
