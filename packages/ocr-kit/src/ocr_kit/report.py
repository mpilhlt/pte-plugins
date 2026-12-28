"""The report about the quality of a text layer, as a pydantic model, so that APIs can return it."""

from typing import Literal, Optional

from pydantic import BaseModel, Field

TextQualityStatus = Literal["missing", "poor", "good"]


class TextQualityReport(BaseModel):
    """Assessment of the text layer of a PDF."""

    status: TextQualityStatus = Field(..., description="'missing': no usable text layer, 'poor': text layer of bad quality, 'good': no problems found")
    summary: str = Field(..., description="One-sentence description of the result")
    reasons: list[str] = Field(default_factory=list, description="Problems that were found")
    page_count: int = Field(0, description="Number of pages in the PDF")
    pages_analyzed: int = Field(0, description="Number of pages that were analyzed")
    pages_without_text: int = Field(0, description="Analyzed pages without a text layer")
    image_only_pages: int = Field(0, description="Analyzed pages that contain images but no text")
    ocr_layer_pages: int = Field(0, description="Analyzed pages with invisible text (an existing OCR layer)")
    char_count: int = Field(0, description="Number of non-whitespace characters found")
    garbled_char_ratio: float = Field(0.0, description="Share of characters that are replacement, control, private-use or unmapped glyph characters")
    plausible_word_ratio: Optional[float] = Field(None, description="Share of tokens that look like words or numbers")
    language: Optional[str] = Field(None, description="Language detected in the text layer")
    language_confidence: Optional[float] = Field(None, description="Confidence of the language detection (0-1)")
    layout_checked: bool = Field(default=False, description="Whether the text layer was compared with the words recognized on sample page images")
    layout_text_match: Optional[float] = Field(default=None, description="Share of words recognized on the page images that match the text layer (0-1)")
    layout_position_match: Optional[float] = Field(default=None, description="Share of matching words that are at the same place in the text layer (0-1)")
    layout_order_agreement: Optional[float] = Field(default=None, description="Share of matching words that are in the same order in the text layer (0-1)")
    ocr_applied: Optional[dict[str, str | list[str]]] = Field(default=None, description="Record of a previous OCR run by this application")
