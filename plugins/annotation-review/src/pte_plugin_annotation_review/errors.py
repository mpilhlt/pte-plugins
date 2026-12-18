"""
Errors of a review request that the user can act on: the routes send them as message codes of the
plugin's catalog (`locales/<locale>.json`), which the browser shows in the user's language.
"""

from __future__ import annotations

from typing import Union

ParamValue = Union[str, int, float, bool, None]

NAMESPACE = "plugin.annotation-review"


class ReviewInputError(ValueError):
    """
    The document or the node to review cannot be reviewed. `code` is the full message code
    (`plugin.annotation-review:errors.<key>`), `params` its parameters; the exception text is the
    English message, for logs and tests.
    """

    def __init__(self, key: str, message: str, **params: ParamValue) -> None:
        super().__init__(message)
        self.code = f"{NAMESPACE}:errors.{key}"
        self.params: dict[str, ParamValue] = params


def not_well_formed(error: Exception) -> ReviewInputError:
    """The document is not well-formed XML; the parser's error text stays untranslated."""
    return ReviewInputError("not_well_formed", f"Document is not well-formed XML: {error}", error=str(error))
