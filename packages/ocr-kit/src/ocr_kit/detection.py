"""Language of a text, with py3langid (a compact n-gram model). The model is loaded on first use and kept."""

import logging
import re
import threading
from typing import Optional

from py3langid.langid import MODEL_FILE, LanguageIdentifier  # type: ignore[import-untyped]

logger = logging.getLogger(__name__)

MIN_TEXT_LENGTH = 100
"""Minimum number of letter characters needed for a reliable detection."""

MAX_TEXT_LENGTH = 20000
"""Maximum number of characters fed to the classifier."""

_identifier: Optional[LanguageIdentifier] = None
_identifier_lock = threading.Lock()


def _get_identifier() -> LanguageIdentifier:
    """Return the cached language identifier, loading the model on first use."""
    global _identifier
    with _identifier_lock:
        if _identifier is None:
            _identifier = LanguageIdentifier.from_model_file(MODEL_FILE, norm_probs=True)
        return _identifier


def classify_language(text: str) -> Optional[tuple[str, float]]:
    """
    Classify the language of a text sample.

    Args:
        text: Text to classify

    Returns:
        Tuple of ISO 639-1 language code and normalized probability (0-1), or None if the
        text is too short or classification fails
    """
    sample = re.sub(r"\s+", " ", text or "").strip()[:MAX_TEXT_LENGTH]
    if sum(1 for c in sample if c.isalpha()) < MIN_TEXT_LENGTH:
        return None
    try:
        lang, confidence = _get_identifier().classify(sample)
    except Exception as e:
        logger.warning(f"Language classification failed: {e}")
        return None
    return str(lang), float(confidence)
