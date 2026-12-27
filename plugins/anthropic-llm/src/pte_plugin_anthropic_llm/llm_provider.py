"""
Anthropic Claude LLM provider connector.

Implements LLMProvider directly (not OpenAICompatibleProvider) since
Anthropic's Messages API (POST /v1/messages) is not the OpenAI
chat/completions wire format - unlike Google's Gemini API, Anthropic has
no OpenAI-compatible endpoint. Uses raw HTTP via get_retry_session, the
same low-level style as inference_kit/openai_compatible.py, rather than
adding the anthropic SDK as a dependency. Uses nothing of an application.
"""

import asyncio
import base64
import logging
from collections.abc import Callable
from pathlib import Path

import requests

from inference_kit import LLMImage, LLMModel, LLMProvider, get_completion_session, get_retry_session, post_completion

logger = logging.getLogger(__name__)

ANTHROPIC_API_VERSION = "2023-06-01"
# Anthropic's Messages API requires max_tokens; LLMProvider.chat_completion has no
# such parameter, so this is a fixed, generous ceiling rather than a per-call knob.
DEFAULT_MAX_TOKENS = 16384
REQUEST_TIMEOUT_SECONDS = 300


class AnthropicLLMProvider(LLMProvider):
    """LLM provider connector for Anthropic's Claude API.

    The shared key is asked for with `shared_key` on every use, so an administrator can set or remove it without a restart. A key passed to the constructor (a user's own key, see with_api_key()) takes precedence.
    """

    def __init__(self, id: str, label: str, api_key: str | None, base_url: str = "https://api.anthropic.com/v1", secret_service: str | None = None, shared_key: Callable[[], str | None] = lambda: None):
        self.id = id
        self.label = label
        self._own_api_key = api_key
        self._shared_key = shared_key
        self._base_url = base_url.rstrip("/")
        self.secret_service = secret_service

    @property
    def _api_key(self) -> str | None:
        return self._own_api_key or self._shared_key() or None

    def has_shared_key(self) -> bool:
        return bool(self._api_key)

    def with_api_key(self, api_key: str) -> "AnthropicLLMProvider":
        return AnthropicLLMProvider(self.id, self.label, api_key, self._base_url, self.secret_service, self._shared_key)

    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self._api_key or "",
            "anthropic-version": ANTHROPIC_API_VERSION,
            "content-type": "application/json",
        }

    def list_models(self) -> list[LLMModel]:
        session = get_retry_session(retries=3, backoff_factor=1.0)
        url = f"{self._base_url}/models"
        response = session.get(url, headers=self._headers(), timeout=30)
        response.raise_for_status()
        entries = response.json().get("data", [])
        return [
            LLMModel(
                id=entry["id"],
                label=entry.get("display_name", entry["id"]),
                # every current Claude model accepts images
                capabilities=frozenset({"chat", "vision"}),
                status=None,
                free=False,
            )
            for entry in entries
            if "id" in entry
        ]

    async def chat_completion(
        self,
        model_id: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
    ) -> str:
        return await asyncio.to_thread(
            self._chat_completion_sync,
            model_id=model_id,
            system_prompt=system_prompt,
            user_content=user_prompt,
            temperature=temperature,
        )

    def supports_pdf_input(self, model_id: str) -> bool:
        return True

    async def chat_completion_with_pdf(
        self,
        model_id: str,
        system_prompt: str,
        user_prompt: str,
        pdf_path: str,
        temperature: float = 0.2,
    ) -> str:
        """Send the PDF as a base64 `document` content block ahead of the prompt text."""
        pdf_data = await asyncio.to_thread(Path(pdf_path).read_bytes)
        user_content: list[dict[str, object]] = [
            {
                "type": "document",
                "source": {"type": "base64", "media_type": "application/pdf", "data": base64.b64encode(pdf_data).decode("ascii")},
            },
            {"type": "text", "text": user_prompt},
        ]
        return await asyncio.to_thread(
            self._chat_completion_sync,
            model_id=model_id,
            system_prompt=system_prompt,
            user_content=user_content,
            temperature=temperature,
        )

    def supports_image_input(self, model_id: str) -> bool:
        return True

    async def chat_completion_with_images(
        self,
        model_id: str,
        system_prompt: str,
        user_prompt: str,
        images: list[LLMImage],
        temperature: float = 0.2,
    ) -> str:
        """Send the images as base64 `image` content blocks, in order, ahead of the prompt text."""
        user_content: list[dict[str, object]] = [
            {
                "type": "image",
                "source": {"type": "base64", "media_type": image["media_type"], "data": base64.b64encode(image["data"]).decode("ascii")},
            }
            for image in images
        ]
        user_content.append({"type": "text", "text": user_prompt})
        return await asyncio.to_thread(
            self._chat_completion_sync,
            model_id=model_id,
            system_prompt=system_prompt,
            user_content=user_content,
            temperature=temperature,
        )

    def _chat_completion_sync(
        self,
        model_id: str,
        system_prompt: str,
        user_content: str | list[dict[str, object]],
        temperature: float,
    ) -> str:
        session = get_completion_session(retries=3, backoff_factor=2.0, read_retries=0)
        url = f"{self._base_url}/messages"

        def post(body: dict[str, object]) -> requests.Response:
            # A 429 is handled by post_completion (Retry-After, anthropic-ratelimit-* headers): raises LLMRateLimitError
            return post_completion(session, url, endpoint=self._base_url, api_key=self._api_key, model_id=model_id, headers=self._headers(), json=body, timeout=REQUEST_TIMEOUT_SECONDS)

        data = {
            "model": model_id,
            "max_tokens": DEFAULT_MAX_TOKENS,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_content}],
            "temperature": temperature,
        }
        response = post(data)
        if response.status_code == 400 and self._error_message(response).startswith("`temperature`"):
            # Newer Claude models reject `temperature` ("is deprecated for this model"), older ones
            # accept it: send it optimistically and retry once without it.
            data_without_temperature = {key: value for key, value in data.items() if key != "temperature"}
            response = post(data_without_temperature)
        response.raise_for_status()
        for block in response.json().get("content", []):
            if block.get("type") == "text":
                return block.get("text", "")
        return ""

    @staticmethod
    def _error_message(response: requests.Response) -> str:
        """The `error.message` of an Anthropic error response, or "" if it has none."""
        try:
            return str(response.json().get("error", {}).get("message", ""))
        except ValueError:
            return ""
