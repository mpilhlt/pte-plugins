"""Google Gemini LLM provider.

The connector (connector.py) works in every application that uses `inference_kit`. The plugin for the
PDF-TEI-Editor is only imported when the editor asks for it, so that importing the package elsewhere
does not import the editor.
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .plugin import GoogleLLMPlugin

__all__ = ["GoogleLLMPlugin"]


def __getattr__(name: str) -> object:
    if name == "GoogleLLMPlugin":
        from .plugin import GoogleLLMPlugin

        return GoogleLLMPlugin
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return [*globals(), *__all__]
