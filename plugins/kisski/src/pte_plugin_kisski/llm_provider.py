"""
KISSKI LLM provider connector.

Uses nothing of an application, unlike the extractor and service in this
package, which belong to the PDF-TEI-Editor.

Reports the `vision` capability for models whose `input` modalities include
`image`; images are sent by OpenAICompatibleProvider.chat_completion_with_images().
Adds live per-model demand/busy status on top of the generic
OpenAICompatibleProvider - Kisski's /models response includes a `demand`
integer per entry, which this module classifies into the shared 3-tier
ModelStatus.availability vocabulary. This classification (thresholds
0 / 1-5 / 6+) matches the sibling zotero-rag project's
backend/utils/kisski.py, reused here as the canonical thresholds rather
than inventing new ones.
"""

from collections.abc import Callable
from typing import Any, Literal

from inference_kit import LLMModel, ModelStatus, OpenAICompatibleProvider, get_retry_session


def _demand_to_availability(demand: int) -> Literal["available", "busy", "very_busy"]:
    if demand == 0:
        return "available"
    if demand <= 5:
        return "busy"
    return "very_busy"


def _capabilities(entry: dict[str, Any]) -> frozenset[str]:
    """`chat`, plus `vision` if the model's `input` modalities in KISSKI's /models include `image`."""
    inputs = entry.get("input")
    if isinstance(inputs, list) and "image" in inputs:
        return frozenset({"chat", "vision"})
    return frozenset({"chat"})


class KisskiLLMProvider(OpenAICompatibleProvider):
    """LLM provider connector for KISSKI Academic Cloud, with live demand status.

    The shared key is asked for with `shared_key` on every use, so an administrator can set or remove it without a restart. A key passed to the constructor (a user's own key, see with_api_key()) takes precedence.
    """

    def __init__(self, id: str, label: str, base_url: str, api_key: str | None, secret_service: str | None = None, shared_key: Callable[[], str | None] = lambda: None):
        self._shared_key = shared_key
        super().__init__(id, label, base_url, api_key, secret_service)

    def with_api_key(self, api_key: str) -> "KisskiLLMProvider":
        return KisskiLLMProvider(self.id, self.label, self._base_url, api_key, self.secret_service, self._shared_key)

    @property
    def _api_key(self) -> str | None:
        return self._own_api_key or self._shared_key() or None

    @_api_key.setter
    def _api_key(self, value: str | None) -> None:
        self._own_api_key = value

    def list_models(self) -> list[LLMModel]:
        session = get_retry_session(retries=3, backoff_factor=1.0)
        url = f"{self._base_url}/models"
        headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        response = session.get(url, headers=headers, timeout=30)
        response.raise_for_status()
        entries = response.json().get("data", [])
        models: list[LLMModel] = []
        for entry in entries:
            if "id" not in entry:
                continue
            try:
                demand = int(entry.get("demand", 0) or 0)
            except (TypeError, ValueError):
                demand = 0
            status = ModelStatus(availability=_demand_to_availability(demand), detail=f"demand: {demand}")
            models.append(
                LLMModel(
                    id=entry["id"],
                    label=entry.get("name", entry["id"]),
                    capabilities=_capabilities(entry),
                    status=status,
                    free=True,
                )
            )
        return models
