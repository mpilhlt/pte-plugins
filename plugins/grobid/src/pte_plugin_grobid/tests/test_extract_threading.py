"""The blocking parts of the GROBID extraction run in threads, not on the event loop."""

import asyncio
import threading
from unittest.mock import patch

from pte_plugin_grobid import extractor as extractor_module
from pte_plugin_grobid.extractor import GrobidTrainingExtractor


def test_extract_runs_the_grobid_requests_and_the_tei_building_in_threads() -> None:
    # A GROBID request can take minutes; on the event loop it would stall the renewal of the
    # extraction job's lease, and the job queue would fail the job
    threads: dict[str, threading.Thread] = {}
    extractor = GrobidTrainingExtractor()

    def fetch(pdf_path, options):
        threads["fetch"] = threading.current_thread()
        return "fetched"

    def build(fetched, metadata, pdf_path, options):
        threads["build"] = threading.current_thread()
        assert fetched == "fetched" and metadata == {"title": "T"}
        return "<TEI/>"

    async def metadata(**_kwargs):
        threads["metadata"] = threading.current_thread()
        return {"title": "T"}

    with (
        patch.object(GrobidTrainingExtractor, "is_available", return_value=True),
        patch.object(extractor, "_fetch_grobid_document", side_effect=fetch),
        patch.object(extractor, "_build_tei_document", side_effect=build),
        patch.object(extractor_module, "get_metadata_for_document", side_effect=metadata),
    ):
        result = asyncio.run(extractor.extract(pdf_path="doc.pdf", options={"doi": "10.1/x"}))

    assert result == "<TEI/>"
    loop_thread = threads["metadata"]
    assert threads["fetch"] is not loop_thread
    assert threads["build"] is not loop_thread
