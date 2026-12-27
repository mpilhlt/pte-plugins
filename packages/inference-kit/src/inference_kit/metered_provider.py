"""
The provider wrapper that records the usage of every completion call (see usage.py), and how a
provider is bound to the user it is used for.
"""

from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Any

from .base import KeyRequiredError, LLMImage, LLMModel, LLMProvider, ProviderNotAvailableError
from .usage import InferenceMode, InferenceUsage, Recorder, metered_call


class MeteredProvider(LLMProvider):
    """A provider bound to the user it is used for, recording each `chat_completion*()` call.

    Returned by `provider_for_user()`. Every other method and attribute
    is the wrapped provider's.
    """

    def __init__(self, inner: LLMProvider, username: str | None, record: Recorder | None = None):
        self._inner = inner
        self._username = username
        self._record = record
        self.id = inner.id
        self.label = inner.label
        self.secret_service = inner.secret_service
        self.uses_user_key = inner.uses_user_key
        self.uses_user_api_key = inner.uses_user_api_key

    @property
    def inner(self) -> LLMProvider:
        """The wrapped provider."""
        return self._inner

    def __getattr__(self, name: str) -> Any:
        # Only called for attributes this class does not define: provider-specific ones
        if name == "_inner":
            raise AttributeError(name)
        return getattr(self._inner, name)

    def _meter(self, model_id: str, mode: InferenceMode = "text", image_count: int = 0) -> AbstractContextManager[InferenceUsage]:
        return metered_call(
            username=self._username,
            provider_id=self.id,
            model_id=model_id,
            mode=mode,
            image_count=image_count,
            own_key=self.uses_user_key,
            record=self._record,
        )

    def for_user(self, username: str | None) -> LLMProvider | None:
        return self._inner.for_user(username)

    def is_available(self) -> bool:
        return self._inner.is_available()

    def has_shared_key(self) -> bool:
        return self._inner.has_shared_key()

    def with_api_key(self, api_key: str) -> LLMProvider:
        return self._inner.with_api_key(api_key)

    def list_models(self) -> list[LLMModel]:
        return self._inner.list_models()

    def supports_pdf_input(self, model_id: str) -> bool:
        return self._inner.supports_pdf_input(model_id)

    def supports_image_input(self, model_id: str) -> bool:
        return self._inner.supports_image_input(model_id)

    async def chat_completion(self, model_id: str, system_prompt: str, user_prompt: str, temperature: float = 0.2) -> str:
        with self._meter(model_id):
            return await self._inner.chat_completion(model_id, system_prompt, user_prompt, temperature)

    async def chat_completion_with_pdf(self, model_id: str, system_prompt: str, user_prompt: str, pdf_path: str, temperature: float = 0.2) -> str:
        with self._meter(model_id, "pdf"):
            return await self._inner.chat_completion_with_pdf(model_id, system_prompt, user_prompt, pdf_path, temperature)

    async def chat_completion_with_images(
        self, model_id: str, system_prompt: str, user_prompt: str, images: list[LLMImage], temperature: float = 0.2
    ) -> str:
        with self._meter(model_id, "image", len(images)):
            return await self._inner.chat_completion_with_images(model_id, system_prompt, user_prompt, images, temperature)


def provider_for_user(
    registered: LLMProvider,
    username: str | None,
    user_key: Callable[[str], str | None],
    record: Recorder | None = None,
) -> MeteredProvider:
    """The provider, ready to be used on behalf of `username`.

    The key of the user takes precedence over the shared one, since usage is then billed to the user.

    Args:
        registered: The provider as the package offers it.
        username: The user, or None for work without one.
        user_key: Returns the key that the user has stored for a `secret_service`. If there is none, it returns None,
            and may raise an error of the application if the provider has no shared key.
        record: Stores the usage of the calls, see usage.set_recorder() for the default.

    Raises:
        ProviderNotAvailableError: if the provider offers nothing to this user.
        KeyRequiredError: if there is neither a key of the user nor a shared one.
    """
    provider = registered.for_user(username)
    if provider is None:
        raise ProviderNotAvailableError(f"LLM provider '{registered.label}' is not available to you")
    service = provider.secret_service
    if service:
        key = user_key(service)
        if key:
            provider = provider.with_api_key(key)
            provider.uses_user_key = True
            provider.uses_user_api_key = True
        elif not provider.has_shared_key():
            raise KeyRequiredError(service, provider.label)
    return MeteredProvider(provider, username, record)


def unwrap_provider(provider: LLMProvider) -> LLMProvider:
    """The provider a MeteredProvider wraps, or the provider itself."""
    return provider.inner if isinstance(provider, MeteredProvider) else provider
