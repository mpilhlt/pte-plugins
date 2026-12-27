"""The connector for endpoints of the administrator's own, for every application that uses `inference_kit`."""

import json
from collections.abc import Mapping, Sequence
from functools import cache
from pathlib import Path

from inference_kit import Entry, Host, InvalidEntryError, KeyService, ListConnector, LLMProvider, Setting, Texts, Value

from .llm_provider import EndpointLLMProvider
from .store import Endpoint, EndpointStore, KeyMode, slugify
from .url_policy import EndpointURLError, check_url, normalize_base_url

LANGUAGES = ("en", "de")
MIN_TIMEOUT, MAX_TIMEOUT = 10, 3600


@cache
def _catalog(language: str) -> dict[str, dict[str, str]]:
    path = Path(__file__).with_name("locales") / f"{language}.json"
    catalog: dict[str, dict[str, str]] = json.loads(path.read_text(encoding="utf-8"))
    return catalog


def _texts(error: EndpointURLError) -> Texts:
    """The message of an error in all languages, from the catalogs of the plugin."""
    section, key = error.code.partition(":")[2].split(".")
    texts: dict[str, str] = {}
    for language in LANGUAGES:
        text = _catalog(language)[section][key]
        for name, value in error.params.items():
            text = text.replace("{{" + name + "}}", value)
        texts[language] = text
    return texts


def _store(host: Host) -> EndpointStore:
    if host.directory is None:
        raise ValueError("The connector needs a directory for its list")
    return EndpointStore(host.directory)


def _entry(endpoint: Endpoint) -> Entry:
    values: dict[str, Value] = {
        "name": endpoint.name,
        "address": endpoint.base_url,
        "key": endpoint.key_mode,
        "models": "\n".join(endpoint.models),
        "vision": endpoint.vision,
        "free": endpoint.free,
        "timeout": endpoint.timeout,
    }
    return Entry(endpoint.id, endpoint.name, values)


class EndpointsConnector(ListConnector):
    """Connects an application with servers that speak the format of OpenAI, such as Ollama or vLLM."""

    id = "endpoints"
    label = "Own endpoints"
    fields = (
        Setting("name", {"en": "Name", "de": "Name"}),
        Setting(
            "address",
            {"en": "Address", "de": "Adresse"},
            help={"en": "For Ollama on the same computer http://localhost:11434/v1", "de": "Für Ollama auf demselben Rechner http://localhost:11434/v1"},
        ),
        Setting(
            "key",
            {"en": "Key", "de": "Schlüssel"},
            "none",
            "choice",
            options={
                "none": {"en": "Not needed", "de": "Nicht nötig"},
                "shared": {"en": "One for everybody", "de": "Einer für alle"},
                "user": {"en": "Each user has their own", "de": "Alle haben ihren eigenen"},
            },
        ),
        Setting(
            "models",
            {"en": "Models", "de": "Modelle"},
            kind="list",
            help={"en": "One in each line. Leave it empty to offer all models of the endpoint.", "de": "Eines in jeder Zeile. Ohne Eintrag werden alle Modelle des Endpunkts angeboten."},
        ),
        Setting("vision", {"en": "The models accept images", "de": "Die Modelle akzeptieren Bilder"}, False, "boolean"),
        Setting("free", {"en": "Everybody may use the models", "de": "Alle dürfen die Modelle verwenden"}, False, "boolean"),
        Setting("timeout", {"en": "Seconds to wait for an answer", "de": "Sekunden, die auf eine Antwort gewartet wird"}, 600, "number"),
    )

    def keys(self, host: Host) -> Sequence[KeyService]:
        return [
            KeyService(endpoint.secret_service, endpoint.name, scope=endpoint.key_mode)
            for endpoint in _store(host).load()
            if endpoint.key_mode != "none"
        ]

    def providers(self, host: Host) -> Sequence[LLMProvider]:
        def provider(endpoint: Endpoint) -> LLMProvider:
            return EndpointLLMProvider(endpoint, shared_key=lambda: host.shared_key(endpoint.secret_service))

        return [provider(endpoint) for endpoint in _store(host).load()]

    def entries(self, host: Host) -> Sequence[Entry]:
        return [_entry(endpoint) for endpoint in _store(host).load()]

    def add(self, host: Host, values: Mapping[str, Value]) -> Entry:
        name = str(values.get("name", "")).strip()
        if not name:
            raise InvalidEntryError({"en": "The name is missing", "de": "Der Name fehlt"})
        try:
            address = normalize_base_url(str(values.get("address", "")))
            check_url(address)
        except EndpointURLError as error:
            raise InvalidEntryError(_texts(error)) from error
        modes: dict[str, KeyMode] = {"none": "none", "shared": "shared", "user": "user"}
        key_mode = modes.get(str(values.get("key", "none")))
        if key_mode is None:
            raise InvalidEntryError({"en": "Unknown choice for the key", "de": "Unbekannte Auswahl für den Schlüssel"})
        timeout = values.get("timeout", 600)
        if not isinstance(timeout, int) or not MIN_TIMEOUT <= timeout <= MAX_TIMEOUT:
            raise InvalidEntryError(
                {"en": f"The time to wait is between {MIN_TIMEOUT} and {MAX_TIMEOUT} seconds", "de": f"Die Wartezeit liegt zwischen {MIN_TIMEOUT} und {MAX_TIMEOUT} Sekunden"}
            )
        models = [line.strip() for line in str(values.get("models", "")).splitlines()]
        endpoint = Endpoint(
            id=slugify(name),
            name=name,
            base_url=address,
            key_mode=key_mode,
            models=tuple(dict.fromkeys(model for model in models if model)),
            vision=bool(values.get("vision")),
            free=bool(values.get("free")),
            timeout=timeout,
        )
        return _entry(_store(host).add(endpoint))

    def remove(self, host: Host, entry_id: str) -> bool:
        return _store(host).remove(entry_id) is not None
