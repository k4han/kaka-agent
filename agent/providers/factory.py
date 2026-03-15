from typing import Any, Optional

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_litellm import ChatLiteLLM
from langchain_openai import ChatOpenAI

from agent.config import settings


def get_providers_config() -> dict[str, dict]:
    """Return provider registry metadata used by create_llm and ACP model picker."""
    return {
        "zai": {
            "default_model": "glm-4.7-flash",
            "models": ["glm-4.7-flash", "glm-4.5-flash"],
            "api_key": settings.zai_api_key,
            "base_url": "https://api.z.ai/api/paas/v4/",
        },
        # "openrouter": {
        #     "default_model": "x-ai/grok-4.1-fast",
        #     "models": ["x-ai/grok-4.1-fast", "openai/gpt-5-mini"],
        #     "api_key": settings.openrouter_api_key,
        #     "base_url": "https://openrouter.ai/api/v1/",
        # },
        # "megallm": {
        #     "default_model": "qwen/qwen3-next-80b-a3b-instruct",
        #     "models": ["qwen/qwen3-next-80b-a3b-instruct", "deepseek/deepseek-r1"],
        #     "api_key": settings.megallm_api_key,
        #     "base_url": "https://ai.megallm.io/v1",
        # },
        "google": {
            "default_model": "gemini-2.5-flash",
            "models": ["gemini-2.5-flash", "gemini-2.5-pro"],
            "api_key": settings.gemini_api_key,
            "factory": lambda m, c: ChatGoogleGenerativeAI(
                model=m, google_api_key=c["api_key"],
            ),
        },
        "mistral": {
            "default_model": "devstral-2512",
            "models": ["devstral-2512", "mistral-medium-latest"],
            "api_key": settings.mistral_api_key,
            "base_url": "https://api.mistral.ai/v1/",
        },
        "copilot": {
            "default_model": "github_copilot/gpt-5-mini",
            "models": ["github_copilot/gpt-5-mini", "github_copilot/gpt-4.1"],
            "extra_headers": {
                "editor-version": "vscode/1.85.1",
                "Copilot-Integration-Id": "vscode-chat"
            },
            "factory": lambda m, c: ChatLiteLLM(
                model=m, extra_headers=c.get("extra_headers", {}),
            ),
        },
        # "opencode": {
        #     "default_model": "kimi-k2.5-free",
        #     "models": ["kimi-k2.5-free", "qwen3-coder-free"],
        #     "api_key": settings.opencode_api_key,
        #     "base_url": "https://opencode.ai/zen/v1",
        # },
        "nvidia": {
            "default_model": "",
            "models": ["minimaxai/minimax-m2.5","qwen/qwen3.5-397b-a17b", "qwen/qwen3.5-122b-a10b", "z-ai/glm5", "moonshotai/kimi-k2-thinking", "deepseek-ai/deepseek-v3.2"],
            "api_key": settings.nvidia_api_key,
            "base_url": "https://integrate.api.nvidia.com/v1",
        },
        # "local": {
        #     "default_model": "qwen3.5",
        #     "models": ["qwen3.5", "qwen3.5-coder"],
        #     "api_key": "",
        #     "base_url": "http://localhost:8080/v1",
        # }
    }


def _format_model_value(provider: str, model_name: str) -> str:
    """Build stable provider/model value, even when model name contains '/'."""
    normalized_provider = str(provider or "").strip()
    normalized_model = str(model_name or "").strip()
    if not normalized_provider or not normalized_model:
        return ""

    prefix = f"{normalized_provider}/"
    if normalized_model.startswith(prefix):
        return normalized_model

    return f"{normalized_provider}/{normalized_model}"


def _is_provider_configured(provider: str, config: dict[str, Any]) -> bool:
    """Return True when provider appears usable in current runtime."""
    if provider == "local":
        return True

    if "api_key" not in config:
        # Some providers (eg. copilot proxy) may authenticate via headers/session.
        return True

    return bool(str(config.get("api_key") or "").strip())


def _normalize_catalog_item(item: Any) -> Optional[dict[str, Any]]:
    """Normalize catalog item from config into a model descriptor."""
    if isinstance(item, str):
        value = item.strip()
        if not value or "/" not in value:
            return None
        provider, model_name = value.split("/", 1)
        normalized_value = _format_model_value(provider, model_name)
        return {
            "provider": provider,
            "model": model_name,
            "value": normalized_value,
            "name": model_name,
            "enabled": True,
        }

    if isinstance(item, dict):
        raw_provider = str(item.get("provider") or "").strip()
        raw_model = str(item.get("model") or "").strip()

        if (not raw_provider or not raw_model) and item.get("value"):
            raw_value = str(item.get("value") or "").strip()
            if "/" in raw_value:
                raw_provider, raw_model = raw_value.split("/", 1)

        if not raw_provider or not raw_model:
            return None

        normalized_value = _format_model_value(raw_provider, raw_model)
        enabled = item.get("enabled", True)
        return {
            "provider": raw_provider,
            "model": raw_model,
            "value": normalized_value,
            "name": str(item.get("name") or raw_model),
            "enabled": bool(enabled),
            "description": str(item.get("description") or "").strip() or None,
        }

    return None


def get_default_model_catalog(
    configured_models: Optional[list[str | dict[str, Any]]] = None,
    include_unconfigured: bool = False,
) -> list[dict[str, Any]]:
    """Return normalized model catalog for provider/model selection UIs."""
    providers_config = get_providers_config()
    seen: set[str] = set()
    catalog: list[dict[str, Any]] = []

    if isinstance(configured_models, list) and configured_models:
        source_items = configured_models
    else:
        source_items = []
        for provider, cfg in providers_config.items():
            models = cfg.get("models") or []
            if not models and cfg.get("default_model"):
                models = [cfg.get("default_model")]
            for model_name in models:
                source_items.append(
                    {
                        "provider": provider,
                        "model": str(model_name or "").strip(),
                        "name": str(model_name or "").strip(),
                        "enabled": True,
                    }
                )

    for item in source_items:
        normalized = _normalize_catalog_item(item)
        if not normalized:
            continue

        value = str(normalized.get("value") or "").strip()
        provider = str(normalized.get("provider") or "").strip()
        enabled = bool(normalized.get("enabled", True))

        if not value or not provider or not enabled:
            continue
        if value in seen:
            continue

        provider_cfg = providers_config.get(provider, {})
        if not include_unconfigured and not _is_provider_configured(provider, provider_cfg):
            continue

        catalog.append(normalized)
        seen.add(value)

    return catalog


def get_default_model_options(
    include_unconfigured: bool = False,
    configured_models: Optional[list[str | dict[str, Any]]] = None,
) -> list[str]:
    """Return model options in provider/model format for ACP model selector."""
    catalog = get_default_model_catalog(
        configured_models=configured_models,
        include_unconfigured=include_unconfigured,
    )
    return [str(item["value"]) for item in catalog if item.get("value")]


def create_llm(provider: Optional[str] = None, model: Optional[str] = None):
    """Factory to create LLM instance

    Args:
        provider: LLM provider (zai, openrouter, megallm, google)
        model: Specific model name (can be in "provider/model" format)

    Returns:
        LLM instance
    """
    providers_config = get_providers_config()

    # 1. Resolve model & provider from inputs
    model = model or settings.default_model

    # If model is in "provider/model_name" format, extract provider
    if model and "/" in model:
        extracted_provider, extracted_model = model.split("/", 1)
        # If provider not explicitly passed, use extracted one
        if not provider:
            provider = extracted_provider
            model = extracted_model
        else:
            # If explicit provider already provided, only get model name (or keep as-is if user intentionally)
            # Here we prioritize input provider, and use separated model name
            model = extracted_model

    # 2. Fallback provider if still None (case where model string doesn't have provider/ layout)
    # Note: settings.default_provider was deleted, so we expect model string to be standard
    # or caller must pass provider.
    if not provider:
         # Try to get from default_model settings if it has standard format
         default_parts = settings.default_model.split("/", 1)
         if len(default_parts) == 2:
             provider = default_parts[0]
             # Use default provider only, model keeps resolved value from above
             # (unless model is None, then already assigned from settings.default_model)

    if not provider:
        raise ValueError("Cannot determine provider. Please configure 'provider/model' or pass provider parameter.")


    # Default factory cho OpenAI-compatible providers
    def _openai_factory(m, c):
        return ChatOpenAI(
            model=m,
            api_key=c["api_key"],
            base_url=c.get("base_url"),
        )

    if provider not in providers_config:
        raise ValueError(f"Provider '{provider}' is not supported. "
                        f"Valid providers: {list(providers_config.keys())}")

    config = providers_config[provider]
    # If model still None after all attempts (can't happen because settings.default_model), get provider default
    model_name = model or config["default_model"]

    # Use factory function if provider has one, otherwise use OpenAI default
    factory_fn = config.get("factory", _openai_factory)
    return factory_fn(model_name, config)
