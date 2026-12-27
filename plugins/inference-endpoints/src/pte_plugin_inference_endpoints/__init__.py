"""OpenAI-compatible endpoints (e.g. Ollama) as LLM providers.

The connector (connector.py) works in every application that uses `inference_kit`. The plugin for the
PDF-TEI-Editor is only imported when the editor asks for it, so that importing the package elsewhere
does not import the editor.
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .plugin import InferenceEndpointsPlugin
    from .routes import router

__all__ = ["InferenceEndpointsPlugin", "router"]


def __getattr__(name: str) -> object:
    if name == "InferenceEndpointsPlugin":
        from .plugin import InferenceEndpointsPlugin

        return InferenceEndpointsPlugin
    if name == "router":
        from .routes import router

        return router
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return [*globals(), *__all__]
