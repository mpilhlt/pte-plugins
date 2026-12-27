"""
What a provider package offers to every application that uses this library.

A package announces a `Connector` with the entry point group `inference_kit.connectors`. The
application calls `installed_connectors()`, shows the settings and keys that a connector describes
in an interface of its own, and gets the providers with `Connector.providers()`.

Importing a connector must not import an application. If a package also contains the plugin of an
application, its `__init__.py` has to load that part only on access.
"""

import logging
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from pathlib import Path
from typing import Literal

from .base import LLMProvider

logger = logging.getLogger(__name__)

GROUP = "inference_kit.connectors"
"""The entry point group under which packages announce their connectors"""

type Texts = Mapping[str, str]
"""A text by language code. English (`en`) is always there."""

type Value = str | bool | int
"""The value of a setting. A list is a text with one entry in each line."""

type SettingKind = Literal["text", "list", "boolean", "number", "choice"]

type KeyScope = Literal["any", "shared", "user"]
"""Who can store a key: users and administrators, only administrators for everybody, or only users for themselves"""


@dataclass(frozen=True)
class Setting:
    """A value that administrators can change."""

    id: str
    labels: Texts
    default: Value = ""
    kind: SettingKind = "text"
    help: Texts = field(default_factory=dict)
    options: Mapping[str, Texts] = field(default_factory=dict)
    """The values of a `choice` with their labels"""


@dataclass(frozen=True)
class KeyService:
    """A service for which somebody has to store a key."""

    id: str
    """The same as `LLMProvider.secret_service` of the providers that use the key of a user"""
    label: str
    url: str = ""
    """Where to get a key"""
    scope: KeyScope = "any"


def _no_key(service: str) -> str | None:
    return None


@dataclass(frozen=True)
class Host:
    """What the application gives to a connector. The functions are asked at each use, so that changes apply at once."""

    setting: Callable[[str], Value]
    """The value of a setting of this connector"""
    shared_key: Callable[[str], str | None] = _no_key
    """The key for everybody of a `KeyService`, or None"""
    directory: Path | None = None
    """Where a connector may keep files of its own. Only a `ListConnector` needs it."""


class Connector(ABC):
    """Connects an application with a service that runs language models."""

    id: str
    label: str
    key_url: str = ""
    """Where to get a key. Empty: the service needs none, or keys() says more."""
    settings: Sequence[Setting] = ()

    def keys(self, host: Host) -> Sequence[KeyService]:
        """The services that need a key, as they are now."""
        return [KeyService(self.id, self.label, self.key_url)] if self.key_url else []

    @abstractmethod
    def providers(self, host: Host) -> Sequence[LLMProvider]:
        """
        The providers as they are now.

        Called for each request, so it must be fast and must not use the network.
        """


@dataclass(frozen=True)
class Entry:
    """An entry of a `ListConnector`."""

    id: str
    label: str
    values: Mapping[str, Value]


class InvalidEntryError(ValueError):
    """The values of an entry are not usable. The texts are meant for the administrator."""

    def __init__(self, texts: Texts) -> None:
        super().__init__(texts["en"])
        self.texts = texts


class ListConnector(Connector):
    """A connector with a list of services that administrators add and remove, such as servers of their own."""

    fields: Sequence[Setting] = ()
    """What describes an entry"""

    @abstractmethod
    def entries(self, host: Host) -> Sequence[Entry]:
        """The entries as they are now."""

    @abstractmethod
    def add(self, host: Host, values: Mapping[str, Value]) -> Entry:
        """
        Add an entry.

        Raises:
            InvalidEntryError: if the values are not usable
        """

    @abstractmethod
    def remove(self, host: Host, entry_id: str) -> bool:
        """Remove an entry. False if there is none with this id. Its keys belong to the application."""


def installed_connectors() -> Iterator[Connector]:
    """The connectors of all installed packages, by name. One that cannot be loaded is logged and left out."""
    for entry in sorted(entry_points(group=GROUP), key=lambda entry: entry.name):
        try:
            connector = entry.load()()
        except Exception as e:  # noqa: BLE001 - a broken package must not stop the others
            logger.error(f"Cannot load the connector '{entry.name}': {e}")
            continue
        if isinstance(connector, Connector):
            yield connector
        else:
            logger.error(f"The entry point '{entry.name}' is not a connector")
