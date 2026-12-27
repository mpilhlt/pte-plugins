"""How providers are bound to users, counted and chosen, and how connectors are found."""

import asyncio
import tempfile
import unittest
from importlib.metadata import EntryPoint
from pathlib import Path
from unittest.mock import patch

from inference_kit import (
    SYSTEM_USER,
    Connector,
    Host,
    InferenceCall,
    InferenceContext,
    KeyRequiredError,
    KeyService,
    LLMProvider,
    LLMRateLimitError,
    OpenAICompatibleProvider,
    ProviderNotAvailableError,
    inference_context,
    installed_connectors,
    matches_any,
    may_use_model,
    metered_call,
    passes_filter,
    provider_for_user,
    report_usage_from_json,
    set_recorder,
    unwrap_provider,
)
from inference_kit.testing import FakeProvider, FakeService, fake_model


class Example(Connector):
    id = "example"
    label = "Example"
    key_url = "https://example.org/keys"

    def providers(self, host: Host) -> list[LLMProvider]:
        return [FakeProvider(self.id, self.label, secret_service=self.id, shared_key=lambda: host.shared_key(self.id))]


class NotAConnector:
    pass


class Hidden(FakeProvider):
    def for_user(self, username: str | None) -> LLMProvider | None:
        return None


class TestProviderForUser(unittest.TestCase):
    def setUp(self) -> None:
        self.calls: list[InferenceCall] = []
        self.shared: str | None = None
        host = Host(setting=lambda id: "", shared_key=lambda service: self.shared)
        [self.registered] = Example().providers(host)

    def ask(self, key: str | None) -> InferenceCall:
        provider = provider_for_user(self.registered, "alice", lambda service: key, self.calls.append)
        asyncio.run(provider.chat_completion("fake-model", "be short", "one two three"))
        return self.calls[-1]

    def test_key_of_the_user_comes_first(self) -> None:
        self.shared = "shared"
        self.assertTrue(self.ask("own").own_key)
        self.assertFalse(self.ask(None).own_key)

    def test_without_any_key(self) -> None:
        with self.assertRaises(KeyRequiredError) as raised:
            provider_for_user(self.registered, "alice", lambda service: None)
        self.assertEqual(raised.exception.service, "example")

    def test_shared_key_applies_at_once(self) -> None:
        self.assertFalse(self.registered.has_shared_key())
        self.shared = "new"
        self.assertTrue(self.registered.has_shared_key())

    def test_registered_provider_stays_as_it_is(self) -> None:
        provider = provider_for_user(self.registered, "alice", lambda service: "own")
        self.assertEqual(provider.key_source(), "user_key")
        self.assertIsNot(unwrap_provider(provider), self.registered)
        self.assertEqual(self.registered.key_source(), "shared")

    def test_provider_that_hides_from_the_user(self) -> None:
        with self.assertRaises(ProviderNotAvailableError):
            provider_for_user(Hidden(), "alice", lambda service: None)

    def test_counts_tokens(self) -> None:
        call = self.ask("own")
        self.assertEqual((call.username, call.provider_id, call.model_id, call.outcome), ("alice", "example", "fake-model", "ok"))
        self.assertEqual((call.usage.prompt_tokens, call.usage.completion_tokens, call.usage.total_tokens), (5, 3, 8))


class TestUsage(unittest.TestCase):
    def setUp(self) -> None:
        self.calls: list[InferenceCall] = []
        set_recorder(self.calls.append)
        self.addCleanup(set_recorder, None)

    def test_reads_openai_and_anthropic_usage(self) -> None:
        with metered_call(username="alice", provider_id="p", model_id="m") as usage:
            report_usage_from_json({"usage": {"prompt_tokens": 120, "completion_tokens": 45, "total_tokens": 165}})
            report_usage_from_json({"usage": {"input_tokens": 10, "output_tokens": 5}})
            report_usage_from_json({"choices": []})
            report_usage_from_json("not json")
        self.assertEqual((usage.prompt_tokens, usage.completion_tokens, usage.total_tokens), (130, 50, 180))

    def test_nested_context_keeps_outer_values(self) -> None:
        with inference_context(stable_id="doc1", feature="outer"), inference_context(feature="inner"):
            with metered_call(username=None, provider_id="p", model_id="m"):
                pass
        self.assertEqual(self.calls[0].context, InferenceContext(stable_id="doc1", feature="inner"))
        self.assertEqual(self.calls[0].username, SYSTEM_USER)

    def test_outcome_of_errors(self) -> None:
        for error in (LLMRateLimitError("limited"), TimeoutError(), ValueError("bad"), asyncio.CancelledError()):
            with self.assertRaises(type(error)), metered_call(username="alice", provider_id="p", model_id="m"):
                raise error
        self.assertEqual([call.outcome for call in self.calls], ["rate_limited", "timeout", "error", "cancelled"])

    def test_errors_of_the_recorder_do_not_break_the_call(self) -> None:
        def broken(call: InferenceCall) -> None:
            raise OSError("disk full")

        with self.assertLogs("inference_kit.usage", "WARNING"), metered_call(username="a", provider_id="p", model_id="m", record=broken):
            pass
        self.assertEqual(self.calls, [])


class TestAccess(unittest.TestCase):
    def setUp(self) -> None:
        self.shared = FakeProvider("p", "Provider")
        self.own = FakeProvider("p", "Provider")
        self.own.uses_user_key = True
        self.model = fake_model("large-pro", free=False)

    def may(self, provider: LLMProvider, administrator: bool = False, free: bool = False, default: str = "") -> bool:
        return may_use_model(
            provider, self.model, administrator=administrator, is_free=lambda p, m: free, is_default=lambda p, m: f"{p}/{m}" == default
        )

    def test_who_may_use_a_paid_model(self) -> None:
        self.assertFalse(self.may(self.shared))
        self.assertTrue(self.may(self.shared, administrator=True))
        self.assertTrue(self.may(self.shared, free=True))
        self.assertTrue(self.may(self.shared, default="p/large-pro"))
        self.assertTrue(self.may(self.own))

    def test_filter_protects_only_the_shared_key(self) -> None:
        self.assertFalse(passes_filter(self.shared, self.model, lambda name: "flash" in name))
        self.assertTrue(passes_filter(self.shared, self.model, lambda name: name == "Provider/large-pro"))
        self.assertTrue(passes_filter(self.own, self.model, lambda name: False))

    def test_parts_of_names(self) -> None:
        self.assertTrue(matches_any(["Provider/Large-Pro"], ["flash", " large "]))
        self.assertFalse(matches_any(["Provider/Large"], ["l.*e", "", " "]))


class TestConnectors(unittest.TestCase):
    def found(self, *entries: EntryPoint) -> list[str]:
        with patch("inference_kit.connector.entry_points", return_value=entries):
            return [connector.id for connector in installed_connectors()]

    def test_broken_packages_do_not_stop_the_others(self) -> None:
        group = "inference_kit.connectors"
        entries = [EntryPoint("a", "missing_module:Connector", group), EntryPoint("b", f"{__name__}:NotAConnector", group), EntryPoint("c", f"{__name__}:Example", group)]
        with self.assertLogs("inference_kit.connector", "ERROR") as logs:
            self.assertEqual(self.found(*entries), ["example"])
        self.assertEqual(len(logs.output), 2)

    def test_keys(self) -> None:
        host = Host(setting=lambda id: "", directory=Path(tempfile.gettempdir()))
        self.assertEqual(Example().keys(host), [KeyService("example", "Example", "https://example.org/keys")])


class TestFakeService(unittest.TestCase):
    def test_answers_like_openai(self) -> None:
        with FakeService(answer="Hello") as service:
            provider = OpenAICompatibleProvider("id", "Label", service.address, "key")
            self.assertEqual([model["id"] for model in provider.list_models()], ["fake-model"])
            self.assertEqual(asyncio.run(provider.chat_completion("fake-model", "s", "u")), "Hello")
        self.assertEqual(service.requests[-1].headers["authorization"], "Bearer key")


if __name__ == "__main__":
    unittest.main()
