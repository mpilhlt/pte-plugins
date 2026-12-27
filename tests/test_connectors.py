"""
The connectors of the provider packages work without the editor, as in other applications.

These tests must not import `fastapi_app`: CI also runs them in an environment without it.
"""

import asyncio
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from inference_kit import (
    Connector,
    Host,
    InferenceCall,
    InvalidEntryError,
    KeyRequiredError,
    KeyService,
    LLMRateLimitError,
    ListConnector,
    installed_connectors,
    provider_for_user,
)
from inference_kit.testing import FakeService


def connector(id: str) -> Connector:
    """An installed connector."""
    return next(found for found in installed_connectors() if found.id == id)


class TestInstalledConnectors(unittest.TestCase):
    def test_all_are_found_and_described(self) -> None:
        found = {found.id: found for found in installed_connectors()}
        self.assertLessEqual({"anthropic", "google", "kisski", "endpoints"}, set(found))
        for each in found.values():
            fields = each.fields if isinstance(each, ListConnector) else each.settings
            for field in fields:
                with self.subTest(connector=each.id, field=field.id):
                    self.assertTrue(field.labels["en"] and field.labels["de"])

    def test_nothing_imports_the_editor(self) -> None:
        code = "import sys; from inference_kit import installed_connectors; print(len(list(installed_connectors())), 'fastapi_app' in sys.modules)"
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
        number, editor = result.stdout.split()
        self.assertGreaterEqual(int(number), 4)
        self.assertEqual(editor, "False")


class TestHostedServices(unittest.TestCase):
    """Anthropic and KISSKI against a server on this computer. Google's SDK has a fixed address."""

    def ask(self, id: str, service: FakeService, own: str | None = None, shared: str | None = None) -> tuple[str, InferenceCall]:
        calls: list[InferenceCall] = []
        host = Host(setting=lambda name: service.address, shared_key=lambda service: shared)
        [registered] = connector(id).providers(host)
        provider = provider_for_user(registered, "alice", lambda service: own, calls.append)
        return asyncio.run(provider.chat_completion("fake-model", "system", "question")), calls[-1]

    def test_answers_with_the_right_key(self) -> None:
        for id, header, form in (("anthropic", "x-api-key", "{}"), ("kisski", "authorization", "Bearer {}")):
            with self.subTest(connector=id), FakeService(answer="Hello") as service:
                answer, call = self.ask(id, service, own="own", shared="shared")
                self.assertEqual((answer, call.own_key, call.usage.total_tokens), ("Hello", True, 15))
                self.assertEqual(service.requests[-1].headers[header], form.format("own"))
                self.ask(id, service, shared="shared")
                self.assertEqual(service.requests[-1].headers[header], form.format("shared"))

    def test_asks_for_a_key(self) -> None:
        for id in ("anthropic", "google", "kisski"):
            with self.subTest(connector=id), FakeService() as service:
                with self.assertRaises(KeyRequiredError) as raised:
                    self.ask(id, service)
                self.assertEqual(raised.exception.service, id)
                self.assertEqual(service.requests, [])

    def test_rate_limit(self) -> None:
        with FakeService(refusals=[(429, {"Retry-After": "600"}, {})]) as service:
            with self.assertRaises(LLMRateLimitError):
                self.ask("anthropic", service, own="limited")

    def test_google_uses_the_shared_key(self) -> None:
        keys: dict[str, str] = {}
        [provider] = connector("google").providers(Host(setting=lambda name: "", shared_key=keys.get))
        self.assertFalse(provider.has_shared_key())
        keys["google"] = "shared"
        self.assertTrue(provider.has_shared_key())


class TestEndpoints(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.keys: dict[str, str] = {}
        self.host = Host(setting=lambda name: "", shared_key=self.keys.get, directory=Path(directory.name))
        found = connector("endpoints")
        assert isinstance(found, ListConnector)
        self.connector = found

    def test_add_use_and_remove(self) -> None:
        with FakeService(answer="Hello", models=["llama"]) as service:
            entry = self.connector.add(self.host, {"name": "My server", "address": service.address + "/", "key": "shared", "free": True})
            self.assertEqual((entry.id, entry.label, entry.values["address"], entry.values["timeout"]), ("my-server", "My server", service.address, 600))
            self.assertEqual(self.connector.entries(self.host), [entry])
            self.assertEqual(self.connector.keys(self.host), [KeyService("inference-endpoint-my-server", "My server", scope="shared")])
            self.keys["inference-endpoint-my-server"] = "secret"
            [provider] = self.connector.providers(self.host)
            self.assertEqual([(model["id"], model["free"]) for model in provider.list_models()], [("llama", True)])
            self.assertEqual(service.requests[-1].headers["authorization"], "Bearer secret")
            self.assertEqual(asyncio.run(provider.chat_completion("llama", "s", "u")), "Hello")
        self.assertTrue(self.connector.remove(self.host, entry.id))
        self.assertFalse(self.connector.remove(self.host, entry.id))
        self.assertEqual(self.connector.providers(self.host), [])

    def test_models_one_in_each_line(self) -> None:
        self.connector.add(self.host, {"name": "a", "address": "http://127.0.0.1:1/v1", "models": "one\n\n two \none"})
        [provider] = self.connector.providers(self.host)
        self.assertEqual([model["id"] for model in provider.list_models()], ["one", "two"])
        self.assertEqual(self.connector.keys(self.host), [])

    def test_unusable_values(self) -> None:
        good = {"name": "a", "address": "http://127.0.0.1/v1"}
        for change, text in (
            ({"name": " "}, "Der Name fehlt"),
            ({"address": "ftp://example.org"}, "Die URL muss mit http:// oder https:// beginnen"),
            ({"address": "http://169.254.169.254/v1"}, "Der Host „169.254.169.254“ verweist"),
            ({"key": "other"}, "Unbekannte Auswahl"),
            ({"timeout": 1}, "Die Wartezeit"),
        ):
            with self.subTest(change=change), self.assertRaises(InvalidEntryError) as raised:
                self.connector.add(self.host, {**good, **change})
            self.assertTrue(raised.exception.texts["de"].startswith(text), raised.exception.texts)
        self.assertEqual(self.connector.entries(self.host), [])


if __name__ == "__main__":
    unittest.main()
