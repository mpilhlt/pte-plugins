"""
The rules for who may use which model. The settings behind them belong to the application.

- With a key or account of their own, users may use every model of the provider.
- With the shared key, a filter applies to everybody. Administrators may use all models that pass
  it, others only the free ones and the default.
"""

from collections.abc import Callable, Sequence

from .base import LLMModel, LLMProvider


def model_name(provider: LLMProvider, model: LLMModel) -> str:
    """The name of a model as users see it: "<provider>/<model>"."""
    return f"{provider.label}/{model['label']}"


def model_id(provider: LLMProvider, model: LLMModel) -> str:
    """The identifier of a model across providers: "<provider id>/<model id>"."""
    return f"{provider.id}/{model['id']}"


def matches_any(texts: Sequence[str], parts: Sequence[str]) -> bool:
    """Whether one of the texts contains one of the parts, regardless of case."""
    lowered = [text.lower() for text in texts]
    return any(part.strip().lower() in text for part in parts if part.strip() for text in lowered)


def passes_filter(provider: LLMProvider, model: LLMModel, allowed: Callable[[str], bool]) -> bool:
    """Whether the filter admits a model. It protects the shared key, so it does not apply to users with their own."""
    return provider.uses_user_key or allowed(model_name(provider, model))


def may_use_model(
    provider: LLMProvider,
    model: LLMModel,
    *,
    administrator: bool,
    is_free: Callable[[LLMProvider, LLMModel], bool],
    is_default: Callable[[str, str], bool],
) -> bool:
    """
    Whether a user may use a model that passes the filter.

    Args:
        provider: The provider as it is for this user, see LLMProvider.uses_user_key.
        model: One of its models.
        administrator: Whether the user is an administrator.
        is_free: Whether the use of a model costs nothing.
        is_default: Whether the provider id and model id are those of the default model.
    """
    return administrator or provider.uses_user_key or is_free(provider, model) or is_default(provider.id, model["id"])
