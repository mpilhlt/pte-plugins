"""
Round-trip tests of the field mappings (tei_mapping.py) against header_builder.

For several sets of form entries: the header built by header_builder reads back as the
same entries, writing unchanged entries leaves the header unchanged, and writing all
entries into an empty header gives the same entries and a schema-valid document.
"""

import copy
import unittest
from pathlib import Path

from lxml import etree

from pte_plugin_archival_edition.fields import FIELD_IDS
from pte_plugin_archival_edition.header_builder import build_class_decl, build_scaffold_header
from pte_plugin_archival_edition.tei_mapping import MAPPINGS, TEI_NS, as_text, read_fields

SCHEMA = Path(__file__).parent.parent / "static" / "schema" / "tei-archival.rng"

LETTER = {
    "doc_id": "TEST-0001",
    "doc_type": "letter",
    "supplied_title": "Letter from Teszt Elek to Jane Example, 12 March 1962",
    "authors": "Teszt, Elek (https://d-nb.info/gnd/118540238)",
    "country": "Hungary",
    "city": "Budapest",
    "repository": "Example Archive",
    "collection": "Nachlass Example",
    "shelfmark": "Box 3, Folder 12, No. 4",
    "date": "1962-03-12",
    "date_evidence": "on the document",
    "place": "Budapest",
    "extent": "1 leaf, 2 pages written",
    "material": "letter paper",
    "form": "original",
    "writing": "mixed",
    "letterhead": "Printed letterhead of the university",
    "later_additions": "[Pencil note by the addressee?]",
    "damage": "small tear at the upper margin",
    "enclosures": "Envelope",
    "languages": "hu; en",
    "summary": "Thanks the addressee for an offprint and proposes a meeting.",
    "keywords": "comparative law; conference; offprint",
    "names": "Example, Jane; University of Vienna",
    "related": "reply to no. TEST-0000; [draft of no. TEST-0002]",
    "publishable": "unclear",
    "restriction": "author still in copyright",
    "rights_holder": "Heirs of Teszt Elek",
    "not_photographed": "2v blank",
    "photographed_by": "Tester, Tom, 2026-10-01",
    "form_filled_by": "Tester, Tom, 2026-10-02",
    "remarks": "Folded twice",
    "senders": "Teszt, Elek",
    "sent_place": "Budapest",
    "sent_date": "[1962-03-12?]",
    "addressees": "Example, Jane (http://www.wikidata.org/entity/Q42); Magyar Tudományos Akadémia",
    "received_place": "Vienna",
    "received_date": "1962-03/1962-04",
    "replies_to": "TEST-0000",
    "replied_by": "TEST-0003",
    "scribe": "Secretary, Susan",
}

PROGRAM = {
    "doc_id": "TEST-0010",
    "doc_type": "conference program",
    "title": "Programme of the Fifth Congress",
    "authors": "Unknown",
    "corporate_author": "International Academy of Comparative Law",
    "date": "[1958?]",
    "date_evidence": "inferred from content",
    "place": "unknown",
    "form": "photocopy",
    "writing": "printed",
    "languages": "French; English",
    "event": "Fifth International Congress of Comparative Law",
    "event_dates": "1958-08-01/1958-08-07",
    "event_place": "Brussels",
    "organisers": "International Academy of Comparative Law; Doe, John",
    "publisher": "Imprimerie Example",
    "creator_role": "speaker",
    "publishable": "yes",
}

PAPER = {
    "doc_id": "TEST-0020",
    "doc_type": "notes",
    "supplied_title": "Notes on a lecture",
    "authors": "Meyer, Anna; Unknown",
    "date": "1970",
    "date_evidence": "postmark",
    "form": "transcript by someone else",
    "writing": "typewritten",
    "stage": "draft",
    "occasion": "Lecture series on legal history",
    "published_as": "Meyer, A., Legal history, 1971",
    "differs": "minor differences",
    "publishable": "no",
}

MANUSCRIPT = {
    "doc_id": "TEST-0030",
    "doc_type": "manuscript of paper or talk",
    "supplied_title": "Talk on comparative law",
    "writing": "handwritten",
    "later_additions": "Corrections in red ink",
    "stage": "fair copy",
    "occasion": "Vienna conference",
    "published_as": "Printed in Example Journal 3 (1963)",
    "differs": "substantial differences",
}

OTHER = {
    "doc_id": "TEST-0040",
    "doc_type": "other: newspaper clipping",
    "date": "1965-05-02",
    "remarks": "Glued to a sheet of paper",
}

EXAMPLES = {"letter": LETTER, "program": PROGRAM, "paper": PAPER, "manuscript": MANUSCRIPT, "other": OTHER}


def build_tei(fields: dict[str, str], namespaced: bool) -> etree._Element:
    """A TEI document with the header header_builder makes from the entries."""
    header, _ = build_scaffold_header(fields, "f-test", "Test project")
    header.insert(1, etree.Element("encodingDesc"))
    header[1].append(build_class_decl())
    tei = etree.Element("TEI")
    tei.append(header)
    text = etree.SubElement(etree.SubElement(etree.SubElement(tei, "text"), "body"), "div", type="letter")
    etree.SubElement(text, "ab", type="blank")
    if namespaced:
        tei = etree.fromstring(etree.tostring(tei).replace(b"<TEI>", f'<TEI xmlns="{TEI_NS}">'.encode()))
    return tei


def expected(fields: dict[str, str]) -> dict[str, str]:
    """The entries header_builder keeps: the supplied title only without a title, no image files."""
    result = {k: v for k, v in fields.items() if k != "image_files"}
    if "title" in result:
        result.pop("supplied_title", None)
    elif "supplied_title" not in result:
        result["supplied_title"] = result["doc_id"]
    if result.get("doc_type", "").lower().startswith("other"):
        result["doc_type"] = "other: " + result["doc_type"].split(":", 1)[1].strip()
    return result


class TestMappingsCoverFields(unittest.TestCase):
    def test_every_field_except_images_has_a_mapping(self):
        self.assertEqual(set(MAPPINGS), set(FIELD_IDS) - {"image_files"})


class TestRoundTrip(unittest.TestCase):
    """header_builder -> read -> write: the entries survive."""

    @classmethod
    def setUpClass(cls):
        cls.schema = etree.RelaxNG(etree.parse(str(SCHEMA)))

    def test_read_built_header(self):
        for name, fields in EXAMPLES.items():
            for namespaced in (False, True):
                with self.subTest(example=name, namespaced=namespaced):
                    self.assertEqual(read_fields(build_tei(fields, namespaced)), expected(fields))

    def test_write_unchanged_keeps_header(self):
        for name, fields in EXAMPLES.items():
            tei = build_tei(fields, True)
            before = etree.tostring(tei)
            for field_id, mapping in MAPPINGS.items():
                with self.subTest(example=name, field=field_id):
                    mapping.write(tei, mapping.read(tei))
                    self.assertEqual(etree.tostring(tei), before)

    def test_write_into_empty_header(self):
        for name, fields in EXAMPLES.items():
            with self.subTest(example=name):
                tei = build_tei({"doc_id": fields["doc_id"]}, True)
                # date_evidence attaches to the date, so write the date first
                write_all(tei, expected(fields))
                self.assertEqual(read_fields(tei), expected(fields))
                self.assertTrue(self.schema.validate(tei), self.schema.error_log)

    def test_write_built_header_is_identical(self):
        """Writing the entries field by field gives the markup of header_builder (up to element order)."""
        for name, fields in EXAMPLES.items():
            with self.subTest(example=name):
                built = build_tei(fields, True)
                written = build_tei({"doc_id": fields["doc_id"]}, True)
                write_all(written, expected(fields))
                self.assertEqual(_canonical(written), _canonical(built))

    def test_change_and_remove(self):
        tei = build_tei(LETTER, True)
        MAPPINGS["date"].write(tei, "[1962-03?]")
        origin = tei.find(f".//{{{TEI_NS}}}origDate")
        self.assertEqual((origin.get("when"), origin.get("ana"), origin.get("cert"), origin.get("evidence")), ("1962-03", "#inferred", "low", "internal"))
        MAPPINGS["addressees"].write(tei, ["Example, Jane"])
        self.assertEqual(MAPPINGS["addressees"].read(tei), ["Example, Jane"])
        self.assertEqual(MAPPINGS["scribe"].read(tei), ["Secretary, Susan"])
        for field_id in ("damage", "extent", "material", "not_photographed"):
            MAPPINGS[field_id].write(tei, "")
        self.assertIsNone(tei.find(f".//{{{TEI_NS}}}supportDesc"))
        self.assertIsNotNone(tei.find(f".//{{{TEI_NS}}}objectDesc[@form='original']"))
        self.assertTrue(self.schema.validate(tei), self.schema.error_log)

    def test_markup_is_structured(self):
        tei = build_tei(LETTER, True)
        p = tei.find(f".//{{{TEI_NS}}}abstract/{{{TEI_NS}}}p")
        self.assertFalse(MAPPINGS["summary"].is_structured(tei))
        etree.SubElement(p, f"{{{TEI_NS}}}persName").text = "Jane"
        self.assertTrue(MAPPINGS["summary"].is_structured(tei))
        self.assertFalse(MAPPINGS["authors"].is_structured(tei))

    def test_authority_ids_become_uris(self):
        tei = build_tei({**LETTER, "authors": "Teszt, Elek (GND 118540238)"}, True)
        self.assertEqual(MAPPINGS["authors"].read(tei), ["Teszt, Elek (https://d-nb.info/gnd/118540238)"])

    def test_locate_finds_the_source_of_every_value(self):
        for name, fields in EXAMPLES.items():
            tei = build_tei(fields, True)
            for field_id, mapping in MAPPINGS.items():
                with self.subTest(example=name, field=field_id):
                    located = mapping.locate(tei)
                    self.assertEqual(bool(located), mapping.read(tei) is not None)
                    self.assertTrue(all(e.getroottree().getroot() is tei for e in located))

    def test_lists_are_lists(self):
        tei = build_tei(LETTER, True)
        self.assertEqual(MAPPINGS["keywords"].read(tei), ["comparative law", "conference", "offprint"])
        self.assertEqual(as_text(MAPPINGS["languages"].read(tei)), "hu; en")


def write_all(tei: etree._Element, fields: dict[str, str]) -> None:
    """Write every field, empty ones too; date_evidence after the date it describes."""
    for field_id in sorted(MAPPINGS, key=lambda f: f == "date_evidence"):
        MAPPINGS[field_id].write(tei, fields.get(field_id, ""))


def _canonical(tei: etree._Element) -> list[str]:
    """The header's elements as sorted path/attribute/text lines (order-insensitive comparison)."""
    header = copy.deepcopy(tei.find(f"{{{TEI_NS}}}teiHeader"))
    lines = []
    for elem in header.iter():
        if not isinstance(elem.tag, str):
            continue
        path = "/".join(etree.QName(e).localname for e in reversed([elem, *elem.iterancestors()]) if e is not tei)
        attrs = " ".join(f"{k}={v}" for k, v in sorted(elem.attrib.items()))
        lines.append(f"{path} [{attrs}] {(elem.text or '').strip()}")
    return sorted(lines)


if __name__ == "__main__":
    unittest.main()
