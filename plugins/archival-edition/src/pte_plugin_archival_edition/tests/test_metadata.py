"""
The archival-edition fields in the editor's metadata registry: TEI and XMP round trips, the core
overrides for the file list, and the embedded-description extractor on a PDF with an XMP description.
"""

import asyncio
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from unittest.mock import patch

import pymupdf
from lxml import etree

from fastapi_app.plugin_api import build_xmp, embed_xmp, merge_pdf_metadata, read_tei, read_xmp, to_doc_metadata, write_tei

from pte_plugin_archival_edition import extractor as extractor_module
from pte_plugin_archival_edition.description import read_pdf_description
from pte_plugin_archival_edition.extractor import EmbeddedDescriptionExtractor
from pte_plugin_archival_edition.metadata import METADATA_FIELDS, entries_from_values, field_id, form_values
from pte_plugin_archival_edition.tests.test_tei_mapping import EXAMPLES, LETTER, build_tei, expected

FIXTURES = Path(__file__).parent / "fixtures"
SCHEMA = Path(__file__).parent.parent / "static" / "schema" / "tei-archival.rng"
NS = {"tei": "http://www.tei-c.org/ns/1.0"}


class TestRegistryFields(unittest.TestCase):

    def test_ids_and_xmp_properties_are_unique(self):
        ids = [f.id for f in METADATA_FIELDS]
        self.assertEqual(len(ids), len(set(ids)))
        props = [f.xmp.qname for f in METADATA_FIELDS if f.xmp]
        self.assertEqual(len(props), len(set(props)), props)
        self.assertIn("dc:identifier", props)
        self.assertIn("ae:pages", props)

    def test_read_tei_gives_form_entries_and_core_values(self):
        values = read_tei(build_tei(LETTER, True), list(METADATA_FIELDS))
        self.assertEqual(values["core.title"], LETTER["supplied_title"])
        self.assertEqual(values["core.authors"], [{"family": "Teszt", "given": "Elek"}])
        self.assertEqual(values["core.date"], "1962-03-12")
        self.assertEqual(values[field_id("shelfmark")], LETTER["shelfmark"])
        self.assertEqual(values[field_id("keywords")], ["comparative law", "conference", "offprint"])
        doc_metadata = to_doc_metadata(values, list(METADATA_FIELDS))
        self.assertEqual(doc_metadata["title"], LETTER["supplied_title"])

    def test_xmp_round_trip(self):
        for name, fields in EXAMPLES.items():
            with self.subTest(example=name):
                values = form_values({**fields, "image_files": "IMG_1.jpg = 1r; IMG_2.jpg = 1v"})
                packet = build_xmp(values, list(METADATA_FIELDS))
                read = read_xmp(packet, list(METADATA_FIELDS))
                entries = entries_from_values(read)
                self.assertEqual(entries, {**expected(fields), "image_files": "IMG_1.jpg = 1r; IMG_2.jpg = 1v"})

    def test_merge_prefer_pdf_into_built_header_changes_nothing(self):
        for name, fields in EXAMPLES.items():
            with self.subTest(example=name):
                tei = build_tei(fields, True)
                before = etree.tostring(tei)
                pdf_values = read_xmp(build_xmp(form_values(fields), list(METADATA_FIELDS)), list(METADATA_FIELDS))
                result = merge_pdf_metadata(tei, pdf_values, list(METADATA_FIELDS), "prefer-pdf")
                self.assertEqual(etree.tostring(tei), before, result)

    def test_write_tei_changes_a_field(self):
        tei = build_tei(LETTER, True)
        result = write_tei(tei, {field_id("shelfmark"): "Box 4", "core.title": "A new title"}, list(METADATA_FIELDS))
        self.assertEqual(sorted(result.changed), sorted([field_id("shelfmark"), "core.title"]))
        values = read_tei(tei, list(METADATA_FIELDS))
        self.assertEqual(values[field_id("shelfmark")], "Box 4")
        # the document had only a supplied title, which is changed
        self.assertEqual(values[field_id("supplied_title")], "A new title")


def make_image_pdf(path: Path, entries: dict[str, str]) -> None:
    """A PDF of the photographed pages of sample-letter.pdf with the description in its XMP."""
    with pymupdf.open(FIXTURES / "sample-letter.pdf") as source:
        images = pymupdf.open()
        images.insert_pdf(source, from_page=source.page_count - 2)
        plain = path.with_suffix(".plain.pdf")
        images.save(plain)
        images.close()
    embed_xmp(plain, path, build_xmp(form_values(entries), list(METADATA_FIELDS)))


@patch.object(extractor_module, "get_authority", lambda: "Test project")
class TestEmbeddedDescriptionExtractor(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pdf = Path(self.tmp.name) / "doc.pdf"
        self.entries = {**LETTER, "image_files": "IMG_0001.jpg = 1r; IMG_0002.jpg = 1v"}
        make_image_pdf(self.pdf, self.entries)
        self.config = patch.object(extractor_module, "get_config", return_value=unittest.mock.MagicMock(get=lambda *a, **k: ["Extraction"]))
        self.config.start()

    def tearDown(self):
        self.config.stop()
        self.tmp.cleanup()

    def test_reads_the_description(self):
        self.assertEqual(read_pdf_description(str(self.pdf)), {**expected(LETTER), "image_files": self.entries["image_files"]})

    def test_header_and_facsimile_from_the_xmp(self):
        xml = asyncio.run(EmbeddedDescriptionExtractor().extract(
            pdf_path=str(self.pdf), options={"transcribe": "no", "stable_id": "abc", "version_label": "Upload from images", "username": "alice"},
        ))
        tei = etree.fromstring(xml.encode("utf-8"))
        schema = etree.RelaxNG(etree.parse(str(SCHEMA)))
        self.assertTrue(schema.validate(tei), schema.error_log)
        self.assertEqual(tei.xpath("//tei:pb/@n", namespaces=NS), ["1r", "1v"])
        self.assertEqual(tei.xpath("//tei:surface/tei:graphic/@url", namespaces=NS), ["IMG_0001.jpg", "IMG_0002.jpg"])
        self.assertTrue(all(w.endswith("px") for w in tei.xpath("//tei:graphic/@width", namespaces=NS)))
        self.assertEqual(tei.xpath("//tei:label[@type='form-pages']/text()", namespaces=NS), ["0"])
        self.assertEqual(tei.xpath("//tei:application[@type='extractor']/@ident", namespaces=NS), ["archival-edition-embedded"])
        self.assertEqual(tei.xpath("//tei:revisionDesc/tei:change/tei:note[@type='label']/text()", namespaces=NS), ["Upload from images"])
        desc = tei.xpath("string(//tei:revisionDesc/tei:change/tei:desc)", namespaces=NS)
        self.assertIn("embedded in the PDF", desc)
        self.assertIn("Tester, Tom", desc)
        self.assertEqual(read_tei(tei, list(METADATA_FIELDS))[field_id("shelfmark")], LETTER["shelfmark"])
        self.assertEqual(EmbeddedDescriptionExtractor.get_info()["metadata_sync"], "prefer-pdf")

    def test_pdf_without_description_is_refused(self):
        with self.assertRaisesRegex(ValueError, "no embedded archival description"):
            asyncio.run(EmbeddedDescriptionExtractor().extract(pdf_path=str(FIXTURES / "sample-letter.pdf"), options={"transcribe": "no"}))


if __name__ == "__main__":
    unittest.main()
