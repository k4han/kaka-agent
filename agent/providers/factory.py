from typing import Any, Optional

from langchain_openai import ChatOpenAI

from agent.config import settings
from agent.providers.registry import (
    ProviderRegistry,
    _format_model_value,
    _is_provider_configured,  # noqa: F401 — re-exported for any direct consumers
    _normalize_catalog_item,  # noqa: F401 — re-exported for any direct consumers
)
from agent.providers.specs import (
    get_builtin_provider_catalog,  # noqa: F401 — re-exported for backward compat
    get_builtin_provider_specs,  # noqa: F401 — re-exported for backward compat
)


def _openai_factory(model_name: str, config: dict[str, Any]):
    return ChatOpenAI(
        model=model_name,
        api_key=config.get("api_key"),
        base_url=config.get("base_url"),
    )


def _get_config_store():
    """Get ConfigStore if service registry is initialized, otherwise return None."""
    try:
        from agent.services.config_store import ConfigStore
        from agent.services.provider import services

        return services.get(ConfigStore)
    except Exception:
        return None


def _get_registry() -> ProviderRegistry:
    """Return a fresh ProviderRegistry bound to the current config store."""
    config_store = _get_config_store()
    return ProviderRegistry(config_store=config_store)


# ---------------------------------------------------------------------------
# Module-level public API — delegates to ProviderRegistry for backward compat
# ---------------------------------------------------------------------------


def get_providers_config() -> dict[str, dict]:
    """Return runtime-capable provider registry used by create_llm and model picker."""
    return _get_registry().get_providers_config()


def get_dashboard_configured_model_catalog(
    include_unconfigured: bool = False,
) -> list[dict[str, Any]]:
    """Return model catalog sourced strictly from dashboard provider config."""
    return _get_registry().get_dashboard_configured_model_catalog(
        include_unconfigured=include_unconfigured,
    )


def get_dashboard_configured_model_options(
    include_unconfigured: bool = False,
) -> list[str]:
    """Return provider/model options sourced strictly from dashboard provider config."""
    return _get_registry().get_dashboard_configured_model_options(
        include_unconfigured=include_unconfigured,
    )


def get_default_model_catalog(
    configured_models: Optional[list[str | dict[str, Any]]] = None,
    include_unconfigured: bool = False,
) -> list[dict[str, Any]]:
    """Return normalized model catalog for provider/model selection UIs."""
    return _get_registry().get_default_model_catalog(
        configured_models=configured_models,
        include_unconfigured=include_unconfigured,
    )


def get_default_model_options(
    include_unconfigured: bool = False,
    configured_models: Optional[list[str | dict[str, Any]]] = None,
) -> list[str]:
    """Return model options in provider/model format for ACP model selector."""
    return _get_registry().get_default_model_options(
        include_unconfigured=include_unconfigured,
        configured_models=configured_models,
    )


# ---------------------------------------------------------------------------
# LLM factory helpers
# ---------------------------------------------------------------------------


def _infer_provider_from_model_hint(
    model_hint: Optional[str],
    providers_config: dict[str, dict[str, Any]],
) -> tuple[Optional[str], Optional[str]]:
    """Infer provider/model pair from configured provider model lists."""
    raw_hint = str(model_hint or "").strip()
    if not raw_hint:
        return None, None

    candidates: list[str] = [raw_hint]
    if "/" in raw_hint:
        candidates.append(raw_hint.split("/", 1)[1])

    for provider_name, provider_cfg in providers_config.items():
        models = provider_cfg.get("models") or []
        for configured_model in models:
            model_value = str(configured_model or "").strip()
            if not model_value:
                continue

            normalized_value = _format_model_value(provider_name, model_value)
            if raw_hint == normalized_value or raw_hint == model_value:
                return provider_name, model_value

            for candidate in candidates:
                if candidate and candidate == model_value:
                    return provider_name, model_value

    return None, None


def create_llm(provider: Optional[str] = None, model: Optional[str] = None):
    """Factory to create LLM instance.

    Args:
        provider: LLM provider (zai, openrouter, megallm, google)
        model: Specific model name (can be in "provider/model" format)

    Returns:
        LLM instance
    """
    providers_config = get_providers_config()
    raw_model_input = str(model or settings.default_model or "").strip()

    model = model or settings.default_model

    if model and "/" in model:
        extracted_provider, extracted_model = model.split("/", 1)
        if not provider:
            provider = extracted_provider
            model = extracted_model
        else:
            model = extracted_model

    if not provider:
        default_parts = settings.default_model.split("/", 1)
        if len(default_parts) == 2:
            provider = default_parts[0]

    provider = str(provider or "").strip() or None
    model = str(model or "").strip() or None

    if not provider:
        raise ValueError("Cannot determine provider. Please configure 'provider/model' or pass provider parameter.")

    if provider not in providers_config:
        inferred_provider, inferred_model = _infer_provider_from_model_hint(
            raw_model_input,
            providers_config,
        )
        if inferred_provider:
            provider = inferred_provider
            if inferred_model:
                model = inferred_model

    if provider not in providers_config:
        raise ValueError(
            f"Provider '{provider}' is not supported. "
            f"Valid providers: {list(providers_config.keys())}"
        )

    config = providers_config[provider]
    model_name = str(model or config["default_model"] or "").strip()
    if not model_name:
        raise ValueError(
            f"Provider '{provider}' has no model configured. "
            "Please set a non-empty default_model or pass model explicitly."
        )

    factory_fn = config.get("factory", _openai_factory)
    return factory_fn(model_name, config)
