"""
Write examples/sample-letter.tei.xml: the extractor's output for a PDF built like the upload dialog
builds it (two stand-in photographs, the fictional letter of the test suite as description), with the
canned transcription of the test suite's fake model instead of a real one.

Usage (from the repository root, PTE_ROOT pointing to a PDF-TEI-Editor checkout):
    uv run --project "$PTE_ROOT" python scripts/make_example_tei.py
"""

import asyncio
import os
import re
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

REPO_ROOT = Path(__file__).resolve().parent.parent
PTE_ROOT = Path(os.environ.get("PTE_ROOT", REPO_ROOT.parents[2] / "pdf-tei-editor")).resolve()
sys.path[:0] = [str(PTE_ROOT), str(REPO_ROOT / "src")]

from pte_plugin_archival_edition import extractor  # noqa: E402
from pte_plugin_archival_edition.tests.pdfs import make_letter_pdf  # noqa: E402
from pte_plugin_archival_edition.tests.test_extractor import FakeProvider  # noqa: E402
from pte_plugin_archival_edition.tests.test_tei_mapping import LETTER  # noqa: E402

OUTPUT = REPO_ROOT / "examples" / "sample-letter.tei.xml"


def main() -> int:
    provider = FakeProvider()
    provider.label = "Example provider"
    config = MagicMock()
    config.get.return_value = ["Extraction"]
    with tempfile.TemporaryDirectory() as tmp, \
            patch.object(extractor, "resolve_inference_model", lambda *args: (provider, "example-model")), \
            patch.object(extractor, "get_authority", lambda: "Example project"), \
            patch.object(extractor, "log_extraction_response", lambda *args, **kwargs: None), \
            patch.object(extractor, "get_config", lambda: config):
        pdf = Path(tmp) / "sample-letter.pdf"
        make_letter_pdf(pdf, LETTER)
        xml = asyncio.run(extractor.ArchivalEditionExtractor().extract(
            pdf_path=str(pdf),
            options={"username": "example", "stable_id": "sample-letter"},
        ))
    # Fixed timestamp so that the example only changes when the output does
    xml = re.sub(r'when="\d{4}-\d{2}-\d{2}T[^"]+"', 'when="2026-10-20T00:00:00Z"', xml)
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(xml + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
