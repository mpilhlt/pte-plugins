"""Text recognition for PDFs, and checks of their text layer, for several applications. See the README."""

from .base import OcrEngine, OcrMethod, OcrOption, OcrOptionValue, OcrResult, OcrUserError, OcrWord, ocr_result
from .languages import normalize_ocr_language, to_iso639_3
from .messages import AnyMessage, Message, ParamValue
from .progress import ProgressReport, ProgressTracker, await_cancellable, progress_reporter, report_progress
from .report import TextQualityReport, TextQualityStatus
from .text_quality import analyze_text_layer

__all__ = [
    "AnyMessage",
    "Message",
    "OcrEngine",
    "OcrMethod",
    "OcrOption",
    "OcrOptionValue",
    "OcrResult",
    "OcrUserError",
    "OcrWord",
    "ParamValue",
    "ProgressReport",
    "ProgressTracker",
    "TextQualityReport",
    "TextQualityStatus",
    "analyze_text_layer",
    "await_cancellable",
    "normalize_ocr_language",
    "ocr_result",
    "progress_reporter",
    "report_progress",
    "to_iso639_3",
]
