"""The connector for Google Gemini, for every application that uses `inference_kit`."""

from collections.abc import Sequence

from inference_kit import Connector, Host, LLMProvider

from .llm_provider import GoogleLLMProvider


class GoogleConnector(Connector):
    """Connects an application with Google's Gemini API."""

    id = "google"
    label = "Google Gemini"
    key_url = "https://aistudio.google.com/apikey"

    def providers(self, host: Host) -> Sequence[LLMProvider]:
        return [GoogleLLMProvider(self.id, self.label, None, self.id, lambda: host.shared_key(self.id))]
