"""
Checks of form entries against the conventions of the Document Description Form, shown as
warnings before a document is created (`MetadataField.check` of the registry fields).
"""

from collections.abc import Callable

from fastapi_app.plugin_api import FieldValue

from .tei_mapping import as_text
from .values import parse_date, parse_languages, parse_value, split_list

Check = Callable[[FieldValue], list[str]]


def check_date(label: str) -> Check:
    """A date: YYYY-MM-DD, YYYY-MM, YYYY or a range start/end, optionally [inferred] or uncertain?."""
    def check(value: FieldValue) -> list[str]:
        entry = as_text(value)
        date = parse_date(entry)
        if date is not None and not date.attrs:
            return [f'{label}: "{entry}" is not YYYY-MM-DD, YYYY-MM, YYYY or a range start/end']
        return []
    return check


def check_person_names(label: str) -> Check:
    """Persons as "Surname, Forename"; a name of several words without a comma is probably a person written the other way round."""
    def check(value: FieldValue) -> list[str]:
        warnings = []
        for item in split_list(as_text(value)):
            text = parse_value(item).text
            if text and "," not in text and text.lower() != "unknown" and " " in text:
                warnings.append(f'{label}: write "{text}" as Surname, Forename')
        return warnings
    return check


def check_languages(label: str) -> Check:
    """Languages as ISO 639 codes or known names; others are left out of the TEI."""
    def check(value: FieldValue) -> list[str]:
        return [f'{label}: "{name}" is no known language name or ISO code and is left out of the TEI' for code, name in parse_languages(as_text(value)) if not code]
    return check
