"""
Regression test: the extractor's get_info()["annotationGuides"] must validate
against the shared AnnotationGuideInfo/ExtractorInfo Pydantic models. A schema
drift here previously caused HTTP 500 on the entire /api/v1/extract/list
endpoint, because extraction.py's router has no per-extractor error isolation.

@testCovers plugins/grobid/src/pte_plugin_grobid/extractor.py
"""

import unittest

from fastapi_app.lib.models.models_extraction import ExtractorInfo
from pte_plugin_grobid.config import has_layout_api


class TestExtractorInfoValidation(unittest.TestCase):
    def test_grobid_extractor_info_validates(self):
        from pte_plugin_grobid.extractor import GrobidTrainingExtractor
        info = GrobidTrainingExtractor.get_info()
        ExtractorInfo(**{**info, "available": True})

    def test_review_units_are_variants(self):
        from pte_plugin_grobid.extractor import GrobidTrainingExtractor
        info = GrobidTrainingExtractor.get_info()
        self.assertEqual(info["reviewUnits"]["grobid.training.references"], ".//listBibl/bibl")
        self.assertTrue(set(info["reviewUnits"]) <= set(info["variants"]))

    @unittest.skipUnless(has_layout_api(), "needs the editor's layout API (plugin API 1.5)")
    def test_segmentation_is_reviewed_by_page(self):
        from pte_plugin_grobid.extractor import GrobidTrainingExtractor
        info = GrobidTrainingExtractor.get_info()
        self.assertEqual(info["reviewUnits"]["grobid.training.segmentation"], "pages")
        codes = [label["code"] for label in info["zoneLabels"]["grobid.training.segmentation"]]
        self.assertIn("note:headnote", codes)
        self.assertTrue(set(info["zoneLabels"]) <= set(info["variants"]))

    def test_segmentation_falls_back_to_zones_without_layout_api(self):
        from unittest import mock

        from pte_plugin_grobid.extractor import GrobidTrainingExtractor
        with mock.patch("pte_plugin_grobid.config.has_layout_api", return_value=False):
            info = GrobidTrainingExtractor.get_info()
        self.assertEqual(info["reviewUnits"]["grobid.training.segmentation"], "./*")
        self.assertEqual(info["zoneLabels"], {})

    def test_segmenting_variants_are_variants(self):
        from pte_plugin_grobid.extractor import GrobidTrainingExtractor
        info = GrobidTrainingExtractor.get_info()
        self.assertEqual(info["segmentingVariants"], ["grobid.training.references.referenceSegmenter"])
        self.assertTrue(set(info["segmentingVariants"]) <= set(info["variants"]))

    def test_every_variant_has_a_label_and_description(self):
        from pte_plugin_grobid.extractor import GrobidTrainingExtractor
        info = GrobidTrainingExtractor.get_info()
        self.assertEqual(set(info["variantInfo"]), set(info["variants"]))
        for variant, entry in info["variantInfo"].items():
            self.assertTrue(entry["label"], variant)
            self.assertIn("GROBID", entry["description"], variant)
        self.assertEqual(info["variantInfo"]["grobid.training.segmentation"]["label"], "Document segmentation")


if __name__ == "__main__":
    unittest.main()
