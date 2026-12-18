"""
Checks of form entries against the conventions of the description form, shown as
warnings before a document is created (`MetadataField.check` of the registry fields). The
warnings are messages of the plugin's catalog (`checks.*`); the browser replaces their parameter
`label` by the translated label of the field.
"""

from collections.abc import Callable

from fastapi_app.lib.i18n.messages import UserMessage, user_message
from fastapi_app.plugin_api import FieldValue

from .tei_mapping import as_text
from .values import parse_date, parse_languages, parse_value, split_list

Check = Callable[[FieldValue], list[UserMessage]]


def check_date(label: str) -> Check:
    """A date: YYYY-MM-DD, YYYY-MM, YYYY or a range start/end, optionally [inferred] or uncertain?."""
    def check(value: FieldValue) -> list[UserMessage]:
        entry = as_text(value)
        date = parse_date(entry)
        if date is not None and not date.attrs:
            return [user_message("plugin.archival-edition:checks.date", {"label": label, "entry": entry})]
        return []
    return check


def check_person_names(label: str) -> Check:
    """Persons as "Surname, Forename"; a name of several words without a comma is probably a person written the other way round."""
    def check(value: FieldValue) -> list[UserMessage]:
        warnings: list[UserMessage] = []
        for item in split_list(as_text(value)):
            text = parse_value(item).text
            if text and "," not in text and text.lower() != "unknown" and " " in text:
                warnings.append(user_message("plugin.archival-edition:checks.person_name", {"label": label, "name": text}))
        return warnings
    return check


def check_languages(label: str) -> Check:
    """Languages as ISO 639 codes or known names; others are left out of the TEI."""
    def check(value: FieldValue) -> list[UserMessage]:
        return [
            user_message("plugin.archival-edition:checks.language", {"label": label, "name": name})
            for code, name in parse_languages(as_text(value)) if not code
        ]
    return check
