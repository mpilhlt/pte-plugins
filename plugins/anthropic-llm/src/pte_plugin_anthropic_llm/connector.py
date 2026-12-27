"""The connector for Anthropic, for every application that uses `inference_kit`."""

from collections.abc import Sequence

from inference_kit import Connector, Host, LLMProvider, Setting

from .llm_provider import AnthropicLLMProvider


class AnthropicConnector(Connector):
    """Connects an application with Anthropic's Claude API."""

    id = "anthropic"
    label = "Anthropic Claude"
    key_url = "https://console.anthropic.com/settings/keys"
    settings = (Setting("address", {"en": "Address", "de": "Adresse"}, "https://api.anthropic.com/v1"),)

    def providers(self, host: Host) -> Sequence[LLMProvider]:
        return [AnthropicLLMProvider(self.id, self.label, None, str(host.setting("address")), self.id, lambda: host.shared_key(self.id))]
