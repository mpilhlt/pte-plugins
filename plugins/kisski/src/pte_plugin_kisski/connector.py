"""The connector for KISSKI, for every application that uses `inference_kit`."""

from collections.abc import Sequence

from inference_kit import Connector, Host, LLMProvider, Setting

from .llm_provider import KisskiLLMProvider


class KisskiConnector(Connector):
    """Connects an application with the KISSKI Academic Cloud."""

    id = "kisski"
    label = "KISSKI Academic Cloud"
    key_url = "https://saia.gwdg.de/dashboard"
    settings = (Setting("address", {"en": "Address", "de": "Adresse"}, "https://chat-ai.academiccloud.de/v1"),)

    def providers(self, host: Host) -> Sequence[LLMProvider]:
        return [KisskiLLMProvider(self.id, self.label, str(host.setting("address")), None, self.id, lambda: host.shared_key(self.id))]
