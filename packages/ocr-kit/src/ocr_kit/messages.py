"""
Messages for users that an application can translate.

A message has a code, its parameters and the English text. An application shows the text, or looks
the code up in a catalog of its own.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Protocol

ParamValue = str | int | float | bool | None
"""A value of a message parameter."""

_PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")

TEXTS: Mapping[str, str] = {
    "plugin.ocrmypdf:run.finished.skip": "Text recognition finished: pages without text were recognized (models: {{models}}).",
    "plugin.ocrmypdf:run.finished.redo": "Text recognition finished: the existing OCR layer was replaced (models: {{models}}).",
    "plugin.ocrmypdf:run.finished.force": "Text recognition finished: all pages were rasterized and recognized (models: {{models}}).",
    "plugin.ocrmypdf:run.finished.vectorize": "Text recognition finished: the text layer was replaced, the pages were kept as vector graphics (models: {{models}}).",
    "plugin.ocrmypdf:run.finished.other": "Text recognition finished: {{mode}} (models: {{models}}).",
    "plugin.ocrmypdf:run.repaired_markers_one": "{{count}} misrecognized footnote marker was corrected.",
    "plugin.ocrmypdf:run.repaired_markers_other": "{{count}} misrecognized footnote markers were corrected.",
    "plugin.ocrmypdf:run.skipped.repair": "Skipped: footnote marker repair.",
    "plugin.ocrmypdf:run.skipped.optimize": "Skipped: image optimization.",
    "plugin.ocrmypdf:run.skipped.both": "Skipped: footnote marker repair, image optimization.",
    "plugin.ocrmypdf:run.not_deskewed": "Skewed pages were not straightened, since the pages were kept as vector graphics.",
    "plugin.ocrmypdf:run.rasterized": "The pages were converted to images, since {{reason}}.",
    "plugin.ocrmypdf:errors.language_not_installed": "Language '{{language}}' is not installed for Tesseract",
    "plugin.ocrmypdf:errors.deskew_in_redo_mode": "Straightening skewed pages is not possible in 'redo' mode",
    "plugin.ocrmypdf:errors.rasterizing_needed": "The text layer could not be replaced without rasterizing the pages: {{reason}}.",
    "plugin.ocrmypdf:errors.password_protected": "The PDF is protected by a password",
    "plugin.ocrmypdf:phases.analyzing_pages": "Analyzing the pages",
    "plugin.ocrmypdf:phases.recognizing": "Recognizing text",
    "plugin.ocrmypdf:phases.processing_images": "Processing the page images",
    "plugin.ocrmypdf:phases.processing": "Processing",
    "plugin.ocrmypdf:phases.text_layer": "Building the text layer",
    "plugin.ocrmypdf:phases.optimizing": "Optimizing images",
    "plugin.ocrmypdf:phases.repairing_markers": "Repairing footnote numbers",
    "plugin.ocrmypdf:phases.analyzing_text_layer": "Analyzing the text layer",
    "plugin.ocrmypdf:phases.outlining": "Converting the text to outlines",
    "plugin.ocrmypdf:phases.checking_outlines": "Checking the converted pages",
}
"""
The English texts by code. `_one` and `_other` are for one and for several, by the parameter `count`.

The PDF-TEI-Editor has the same texts in the catalogs of its plugin `ocrmypdf`, with translations.
"""


class AnyMessage(Protocol):
    """What the library needs of a message, so that applications can also use a class of their own."""

    @property
    def code(self) -> str: ...

    @property
    def params(self) -> Mapping[str, ParamValue]: ...

    @property
    def message(self) -> str: ...


@dataclass(frozen=True)
class Message:
    """A message for the user."""

    code: str
    params: dict[str, ParamValue] = field(default_factory=dict)
    message: str = ""
    """The text in English"""


def user_message(code: str, params: dict[str, ParamValue] | None = None) -> Message:
    """A message with its English text. A code that TEXTS does not have is its own text."""
    values = params or {}
    plural = "_one" if values.get("count") == 1 else "_other"
    text = TEXTS.get(code) or TEXTS.get(code + plural) or code

    def value(match: re.Match[str]) -> str:
        found = values.get(match.group(1))
        return match.group(0) if found is None else str(found)

    return Message(code, values, _PLACEHOLDER.sub(value, text))
