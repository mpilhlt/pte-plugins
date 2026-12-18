"""
The backfill menu endpoint asks for a collection with a message the browser translates.

@testCovers plugins/metadata-extraction/src/pte_plugin_metadata_extraction/plugin.py
"""

import unittest
from unittest import mock


class TestBackfillEndpoint(unittest.IsolatedAsyncioTestCase):
    async def test_without_collection_returns_a_coded_error(self):
        from pte_plugin_metadata_extraction.plugin import MetadataExtractionPlugin

        result = await MetadataExtractionPlugin().backfill(mock.MagicMock(), {})
        self.assertTrue(result["notify"])
        self.assertEqual(result["error"]["code"], "plugin.metadata-extraction:backfill.no_collection")
        self.assertEqual(result["error"]["message"], "Please select a collection first.")

    async def test_with_collection_opens_the_options_page(self):
        from pte_plugin_metadata_extraction.plugin import MetadataExtractionPlugin

        result = await MetadataExtractionPlugin().backfill(mock.MagicMock(), {"collection": "c 1"})
        self.assertEqual(result["outputUrl"], "/api/plugins/metadata-extraction/backfill/options?collection=c+1")
