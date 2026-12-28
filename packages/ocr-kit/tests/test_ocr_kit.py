"""Unit tests for language codes, the analysis of the text layer, the layout check, messages and progress."""

import io
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
from ocr_kit import OcrWord, analyze_text_layer
from ocr_kit.languages import normalize_ocr_language, to_iso639_3
from ocr_kit.layout_check import (
    LayoutCheckResult,
    apply_layout_check,
    check_text_layout,
    compare_words,
    extract_layer_words,
    normalize_word,
)
from ocr_kit.messages import user_message
from ocr_kit.progress import ProgressTracker, progress_reporter, report_progress
from ocr_kit.report import TextQualityReport
from ocr_kit.text_quality import _CID_RE, _is_plausible_token, has_suspicious_marker, pages_needing_review
from PIL import Image, ImageDraw
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

FIXTURES = Path(__file__).parent / "fixtures"
TEXT_PDF = FIXTURES / "test-document.pdf"
EMPTY_PDF = FIXTURES / "empty.pdf"


class JobCancelled(BaseException):
    """What an application raises to stop a run."""


def make_image_only_pdf(path: Path) -> None:
    """Write a one-page PDF that contains only an image (a fake scan)."""
    image = Image.new("RGB", (600, 800), "white")
    ImageDraw.Draw(image).rectangle((50, 50, 550, 100), fill="black")
    buffer = io.BytesIO()
    image.save(buffer, format="PDF", resolution=72)
    path.write_bytes(buffer.getvalue())


class TestLanguages(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(normalize_ocr_language("de"), "de")
        self.assertEqual(normalize_ocr_language("deu"), "de")
        self.assertEqual(normalize_ocr_language("ger"), "de")
        self.assertEqual(normalize_ocr_language("EN_us"), "en-US")
        self.assertEqual(normalize_ocr_language("zh-hans"), "zh-Hans")
        self.assertEqual(normalize_ocr_language("grc"), "grc")
        self.assertIsNone(normalize_ocr_language("English"))
        self.assertIsNone(normalize_ocr_language(None))

    def test_to_iso639_3(self):
        self.assertEqual(to_iso639_3("de-Latf"), "deu")
        self.assertEqual(to_iso639_3("fr"), "fra")
        self.assertEqual(to_iso639_3("grc"), "grc")
        self.assertIsNone(to_iso639_3("x"))


class TestTextQuality(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_good_text_layer(self):
        report = analyze_text_layer(TEXT_PDF)
        self.assertEqual(report.status, "good")
        self.assertEqual(report.language, "en")
        self.assertEqual(report.page_count, 5)
        self.assertEqual(report.reasons, [])

    def test_missing_text_layer(self):
        report = analyze_text_layer(EMPTY_PDF)
        self.assertEqual(report.status, "missing")
        self.assertEqual(report.char_count, 0)

    def test_scanned_pages_are_detected(self):
        path = self.tmp / "scan.pdf"
        make_image_only_pdf(path)
        report = analyze_text_layer(path)
        self.assertEqual(report.status, "missing")
        self.assertEqual(report.image_only_pages, 1)
        self.assertIn("scans", report.reasons[0])

    def test_token_heuristics(self):
        for token in ["word", "(Smith,", "1999.", "§", "e.g.", "well-known", "GmbH", "„Zitat“"]:
            self.assertTrue(_is_plausible_token(token), token)
        for token in ["l1ne", "w,ord", "t)h(e", "ii;:j"]:
            self.assertFalse(_is_plausible_token(token), token)
        self.assertEqual(len(_CID_RE.findall("(cid:12)(cid:3) /C80/C117 normal")), 4)


def make_text_pdf(path: Path, page_texts: list[str]) -> None:
    """Write a PDF with one line of Helvetica text per page (an empty string gives a blank page)."""
    writer = PdfWriter()
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
    font_ref = writer._add_object(font)
    for text in page_texts:
        page = writer.add_blank_page(width=612, height=792)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})})
        if text:
            escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            stream = DecodedStreamObject()
            stream.set_data(f"BT /F1 12 Tf 50 700 Td ({escaped}) Tj ET".encode("latin-1"))
            page[NameObject("/Contents")] = writer._add_object(stream)
    with open(path, "wb") as f:
        writer.write(f)


CLEAN_TEXT = "The court held that the contract was valid and binding on all parties."


class TestPagesNeedingReview(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def _review(self, texts: list[str]) -> list[int]:
        path = self.tmp / "doc.pdf"
        make_text_pdf(path, texts)
        return pages_needing_review(path)

    def test_clean_page_not_selected(self):
        self.assertEqual(self._review([CLEAN_TEXT]), [])

    def test_page_with_misread_marker_selected(self):
        self.assertEqual(self._review([CLEAN_TEXT, "haftet nach der neuen Regel?!?). Weitere Folgen sind nicht zu erwarten"]), [1])

    def test_page_with_misread_marker_without_bracket_selected(self):
        self.assertEqual(self._review([CLEAN_TEXT, "haftet nach der neuen Regel?!? Weitere Folgen sind nicht zu erwarten"]), [1])

    def test_misread_markers_flagged(self):
        markers = [
            "tut?!?)", "tut?'?)", 'stellen?">)', "lassen‘'”).", "kénne!).", "sei!™).", "würde‘).", "werden“!%).",
            "Regel’).", "persönlich'‘).", "vorsieht'*).",
            "tut?!?", "sei!™.", "werden“!%", "lassen‘'”.", "Regel®", "vorsieht*", "siehe ?! unten",
        ]
        for marker in markers:
            self.assertTrue(has_suspicious_marker(f"Das {marker} und mehr"), marker)

    def test_ordinary_prose_not_flagged(self):
        prose = [
            "sei!", "(siehe oben!)", "Peter’s", "„Wort“.", "Regel’.", "kénne!.", "„Was nun?“", "sagte „Nein!“, und",
            "(vgl. „Wort“)", "Er sagte: 'Ja'.", "50 % der Fälle", "um 20° gedreht",
        ]
        for text in prose:
            self.assertFalse(has_suspicious_marker(f"Das {text} und mehr"), text)
        self.assertFalse(has_suspicious_marker(CLEAN_TEXT))

    def test_garbled_page_selected(self):
        self.assertEqual(self._review([CLEAN_TEXT, "l1ne w,ord t)h(e ii;:j x9z#q tb3 k8j2 m,n,b vv;; qq!!zz"]), [1])

    def test_page_without_text_not_selected(self):
        self.assertEqual(self._review(["", "ab"]), [])


def word(text: str, left: float, top: float, width: float = 0.05, height: float = 0.01) -> OcrWord:
    """Create a word box."""
    return OcrWord(text=text, left=left, top=top, right=left + width, bottom=top + height)


def page_words(page_index: int) -> list[OcrWord]:
    """Return the words of the text layer of a page of TEXT_PDF."""
    document = pdfium.PdfDocument(str(TEXT_PDF))
    try:
        return extract_layer_words(document[page_index])
    finally:
        document.close()


def shifted(words: list[OcrWord], dy: float) -> list[OcrWord]:
    """Move word boxes down by a fraction of the page height."""
    return [OcrWord(w.text, w.left, w.top + dy, w.right, w.bottom + dy) for w in words]


class TestLayoutCheck(unittest.TestCase):
    def test_normalize_word(self):
        self.assertEqual(normalize_word("Müller,"), "muller")
        self.assertEqual(normalize_word("(e.g."), "eg")
        self.assertEqual(normalize_word("—"), "")

    def test_identical_words_match(self):
        words = [word(f"word{i}", 0.1 + (i % 10) * 0.08, 0.1 + (i // 10) * 0.02) for i in range(40)]
        comparison = compare_words(words, words)
        self.assertEqual((comparison.common_words, comparison.positioned_words, comparison.ordered_words), (40, 40, 40))

    def test_fragmented_words_do_not_match(self):
        recognized = [word("recognition", 0.1, 0.1, 0.2), word("quality", 0.32, 0.1, 0.15)]
        layer = [word("recog", 0.1, 0.1, 0.09), word("nition", 0.2, 0.1, 0.1), word("qua", 0.32, 0.1, 0.07), word("lity", 0.4, 0.1, 0.07)]
        self.assertEqual(compare_words(layer, recognized).common_words, 0)

    def test_misplaced_words_are_not_positioned(self):
        recognized = [word(f"word{i}", 0.1, 0.1 + i * 0.02) for i in range(30)]
        comparison = compare_words(shifted(recognized, 0.3), recognized)
        self.assertEqual(comparison.common_words, 30)
        self.assertEqual(comparison.positioned_words, 0)

    def test_reordered_words(self):
        recognized = [word(f"word{i}", 0.1, 0.1 + i * 0.02) for i in range(30)]
        layer = recognized[15:] + recognized[:15]
        comparison = compare_words(layer, recognized)
        self.assertEqual(comparison.positioned_words, 30)
        self.assertEqual(comparison.ordered_words, 15)

    def test_extract_layer_words(self):
        words = page_words(1)
        self.assertGreater(len(words), 100)
        self.assertEqual(words[0].text, "used")
        for w in words:
            self.assertTrue(0 <= w.left < w.right <= 1 and 0 <= w.top < w.bottom <= 1, w)

    def test_check_text_layout_good(self):
        result = check_text_layout(TEXT_PDF, lambda image: page_words(int(image.stem.split("-")[1])))
        self.assertEqual(len(result.pages_checked), 3)
        self.assertEqual((result.text_match, result.position_match, result.order_agreement), (1.0, 1.0, 1.0))
        self.assertEqual(result.reasons, [])

    def test_check_text_layout_misplaced(self):
        result = check_text_layout(TEXT_PDF, lambda image: shifted(page_words(int(image.stem.split("-")[1])), 0.05))
        self.assertEqual(result.text_match, 1.0)
        self.assertLess(result.position_match or 0, 0.2)
        self.assertEqual(len(result.reasons), 1)
        self.assertIn("where they appear on the page", result.reasons[0])

    def test_check_text_layout_mismatch(self):
        result = check_text_layout(TEXT_PDF, lambda image: [word(f"other{i}", 0.1, 0.1 + i * 0.01) for i in range(40)])
        self.assertEqual(result.text_match, 0.0)
        self.assertIn("match the text layer", result.reasons[0])

    def test_check_text_layout_without_comparable_pages(self):
        self.assertEqual(check_text_layout(TEXT_PDF, lambda image: []).pages_checked, [])
        self.assertEqual(check_text_layout(EMPTY_PDF, lambda image: []).pages_checked, [])

    def test_apply_layout_check(self):
        report = TextQualityReport(status="good", summary="fine")
        apply_layout_check(report, LayoutCheckResult(pages_checked=[1], text_match=0.9, position_match=0.95, order_agreement=1.0))
        self.assertEqual((report.status, report.layout_checked, report.layout_text_match), ("good", True, 0.9))
        apply_layout_check(report, LayoutCheckResult(pages_checked=[1], text_match=0.9, position_match=0.1, order_agreement=1.0, reasons=["misplaced"]))
        self.assertEqual((report.status, report.reasons), ("poor", ["misplaced"]))
        self.assertIn("does not match the page", report.summary)


class TestProgressTracker(unittest.TestCase):
    def test_eta_is_extrapolated_per_phase(self):
        now = [100.0]
        reports: list[dict[str, Any]] = []
        tracker = ProgressTracker(lambda **fields: reports.append(fields), clock=lambda: now[0])
        tracker.report("Recognizing text", 0, 10, "page")
        now[0] = 120.0
        tracker.report("Recognizing text", 2, 10, "page")
        # 2 pages in 20 s: 8 pages left take 80 s
        self.assertEqual(reports[-1], {"phase": "Recognizing text", "done": 2, "total": 10, "unit": "page", "eta_seconds": 80})
        # a new phase starts its own clock; phases without counts have no estimate
        tracker.report("Repairing footnote numbers")
        self.assertIsNone(reports[-1]["eta_seconds"])
        now[0] = 130.0
        tracker.report("Optimizing images", 5, 5, "image")
        self.assertEqual(reports[-1]["eta_seconds"], 0)

    def test_report_without_reporter_is_ignored(self):
        report_progress("Recognizing text", 1, 2)

    def test_report_raises_when_cancelled(self):
        cancelled = [False]
        reports: list[dict[str, Any]] = []

        def check_cancelled() -> None:
            if cancelled[0]:
                raise JobCancelled()

        with progress_reporter(lambda **fields: reports.append(fields), check_cancelled):
            report_progress("Recognizing text", 1, 2)
            cancelled[0] = True
            with self.assertRaises(JobCancelled):
                report_progress("Recognizing text", 2, 2)
        self.assertEqual(len(reports), 1)


class TestMessages(unittest.TestCase):
    def test_texts(self):
        self.assertEqual(user_message("plugin.ocrmypdf:errors.language_not_installed", {"language": "fr"}).message, "Language 'fr' is not installed for Tesseract")
        self.assertEqual(user_message("plugin.ocrmypdf:run.repaired_markers", {"count": 2}).message, "2 misrecognized footnote markers were corrected.")
        self.assertEqual(user_message("Text of its own").message, "Text of its own")

    def test_all_codes_have_texts(self):
        """A code without a text would be shown to users as it is."""
        root = Path(sys.modules["ocr_kit"].__file__ or "").parent / "ocrmypdf"
        codes = {code for file in root.glob("*.py") for code in re.findall(r'"(plugin\.ocrmypdf:(?:run|errors|phases)[.\w]+)"', file.read_text())}
        self.assertGreater(len(codes), 15)
        for code in codes:
            with self.subTest(code=code):
                self.assertNotEqual(user_message(code, {"count": 1}).message, code)

    def test_the_checks_do_not_need_ocrmypdf(self):
        code = "import sys, ocr_kit, ocr_kit.layout_check; print('ocrmypdf' in sys.modules, 'fastapi_app' in sys.modules)"
        self.assertEqual(subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.split(), ["False", "False"])


if __name__ == "__main__":
    unittest.main()
