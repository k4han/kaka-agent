from copy import deepcopy
from typing import Any, Optional

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_litellm import ChatLiteLLM
from langchain_openai import ChatOpenAI

from agent.config import settings


def _openai_factory(model_name: str, config: dict[str, Any]):
    return ChatOpenAI(
        model=model_name,
        api_key=config.get("api_key"),
        base_url=config.get("base_url"),
    )


def get_builtin_provider_specs() -> dict[str, dict[str, Any]]:
    """Return built-in provider templates used by dashboard and runtime merge."""
    return {
        "zai": {
            "provider_id": "zai",
            "display_name": "Z.AI",
            "type": "builtin",
            "runtime_supported": True,
            "default_model": "glm-4.7-flash",
            "models": ["glm-4.7-flash", "glm-4.5-flash"],
            "base_url": "https://api.z.ai/api/paas/v4/",
        },
        "openrouter": {
            "provider_id": "openrouter",
            "display_name": "OpenRouter",
            "type": "builtin",
            "runtime_supported": False,
            "default_model": "x-ai/grok-4.1-fast",
            "models": ["x-ai/grok-4.1-fast", "openai/gpt-5-mini"],
            "base_url": "https://openrouter.ai/api/v1/",
        },
        "megallm": {
            "provider_id": "megallm",
            "display_name": "MegaLLM",
            "type": "builtin",
            "runtime_supported": False,
            "default_model": "qwen/qwen3-next-80b-a3b-instruct",
            "models": ["qwen/qwen3-next-80b-a3b-instruct", "deepseek/deepseek-r1"],
            "base_url": "https://ai.megallm.io/v1",
        },
        "google": {
            "provider_id": "google",
            "display_name": "Google Gemini",
            "type": "builtin",
            "runtime_supported": True,
            "default_model": "gemini-2.5-flash",
            "models": ["gemini-2.5-flash", "gemini-2.5-pro"],
            "factory": lambda m, c: ChatGoogleGenerativeAI(
                model=m,
                google_api_key=c.get("api_key"),
            ),
        },
        "mistral": {
            "provider_id": "mistral",
            "display_name": "Mistral",
            "type": "builtin",
            "runtime_supported": True,
            "default_model": "devstral-2512",
            "models": ["devstral-2512", "mistral-medium-latest"],
            "base_url": "https://api.mistral.ai/v1/",
        },
        "copilot": {
            "provider_id": "copilot",
            "display_name": "GitHub Copilot",
            "type": "builtin",
            "runtime_supported": True,
            "default_model": "github_copilot/gpt-5-mini",
            "models": ["github_copilot/gpt-5-mini", "github_copilot/gpt-4.1"],
            "extra_headers": {
                "editor-version": "vscode/1.85.1",
                "Copilot-Integration-Id": "vscode-chat",
            },
            "factory": lambda m, c: ChatLiteLLM(
                model=m,
                extra_headers=c.get("extra_headers", {}),
            ),
        },
        "opencode": {
            "provider_id": "opencode",
            "display_name": "OpenCode",
            "type": "builtin",
            "runtime_supported": False,
            "default_model": "kimi-k2.5-free",
            "models": ["kimi-k2.5-free", "qwen3-coder-free"],
            "base_url": "https://opencode.ai/zen/v1",
        },
        "nvidia": {
            "provider_id": "nvidia",
            "display_name": "NVIDIA",
            "type": "builtin",
            "runtime_supported": True,
            "default_model": "",
            "models": [
                "minimaxai/minimax-m2.5",
                "qwen/qwen3.5-397b-a17b",
                "qwen/qwen3.5-122b-a10b",
                "z-ai/glm5",
                "moonshotai/kimi-k2-thinking",
                "deepseek-ai/deepseek-v3.2",
            ],
            "base_url": "https://integrate.api.nvidia.com/v1",
        },
    }


def get_builtin_provider_catalog() -> list[dict[str, Any]]:
    """Return built-in provider metadata for dashboard dropdowns."""
    result: list[dict[str, Any]] = []
    for provider_id, spec in get_builtin_provider_specs().items():
        result.append(
            {
                "provider_id": provider_id,
                "display_name": str(spec.get("display_name") or provider_id),
                "type": "builtin",
                "runtime_supported": bool(spec.get("runtime_supported", True)),
                "default_model": str(spec.get("default_model") or ""),
                "models": list(spec.get("models") or []),
            }
        )
    return result


def _get_config_store():
    """Get ConfigStore if service registry is initialized, otherwise return None."""
    try:
        from agent.services.config_store import ConfigStore
        from agent.services.registry import ServiceRegistry

        return ServiceRegistry.get(ConfigStore)
    except Exception:
        return None


def _load_runtime_provider_map() -> dict[str, dict[str, Any]]:
    """Read provider definitions persisted by dashboard from ConfigStore."""
    config_store = _get_config_store()
    if not config_store:
        return {}

    data = config_store.get("agent.providers")
    if isinstance(data, dict):
        result: dict[str, dict[str, Any]] = {}
        for provider_id, raw in data.items():
            if isinstance(raw, dict):
                normalized_id = str(provider_id or "").strip()
                if normalized_id:
                    result[normalized_id] = deepcopy(raw)
        return result

    return {}


def _load_provider_api_key(provider_id: str) -> Optional[str]:
    """Read provider API key from SecretStore-backed ConfigStore path."""
    config_store = _get_config_store()
    if not config_store:
        return None

    value = config_store.get(f"agent.providers.{provider_id}.api_key")
    if value is None:
        return None

    normalized = str(value or "").strip()
    if not normalized:
        return None
    return normalized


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


def get_dashboard_configured_model_catalog(
    include_unconfigured: bool = False,
) -> list[dict[str, Any]]:
    """Return model catalog sourced strictly from dashboard provider config."""
    runtime_map = _load_runtime_provider_map()
    if not runtime_map:
        return []

    builtins = get_builtin_provider_specs()
    providers_config = get_providers_config()
    seen: set[str] = set()
    catalog: list[dict[str, Any]] = []

    source_items: list[dict[str, Any]] = []
    for provider_id, item in runtime_map.items():
        if not isinstance(item, dict):
            continue
        if item.get("enabled") is False:
            continue

        provider_type = str(item.get("type") or "").strip()
        models: list[str] = []

        if provider_type == "builtin":
            models_raw = item.get("models") or []
            if isinstance(models_raw, list) and models_raw:
                models = [str(m).strip() for m in models_raw if str(m or "").strip()]
            if not models:
                builtin_key = str(item.get("builtin_key") or provider_id).strip().lower()
                builtin_spec = builtins.get(builtin_key, {})
                models = [str(m).strip() for m in (builtin_spec.get("models") or []) if str(m or "").strip()]
        elif provider_type == "openai_compatible":
            models_raw = item.get("models") or []
            models = [str(m).strip() for m in models_raw if str(m or "").strip()]
        else:
            continue

        for model_name in models:
            source_items.append(
                {
                    "provider": provider_id,
                    "model": model_name,
                    "name": model_name,
                    "enabled": True,
                }
            )

    for item in source_items:
        normalized = _normalize_catalog_item(item)
        if not normalized:
            continue

        value = str(normalized.get("value") or "").strip()
        provider = str(normalized.get("provider") or "").strip()

        if not value or not provider:
            continue
        if value in seen:
            continue

        provider_cfg = providers_config.get(provider, {})
        if not include_unconfigured and not _is_provider_configured(provider, provider_cfg):
            continue

        catalog.append(normalized)
        seen.add(value)

    return catalog


def get_dashboard_configured_model_options(
    include_unconfigured: bool = False,
) -> list[str]:
    """Return provider/model options sourced strictly from dashboard provider config."""
    catalog = get_dashboard_configured_model_catalog(
        include_unconfigured=include_unconfigured,
    )
    return [str(item["value"]) for item in catalog if item.get("value")]


def get_providers_config() -> dict[str, dict]:
    """Return runtime-capable provider registry used by create_llm and model picker."""
    specs = get_builtin_provider_specs()
    runtime_map = _load_runtime_provider_map()
    has_runtime_source = bool(runtime_map)
    providers: dict[str, dict[str, Any]] = {}

    for provider_id, spec in specs.items():
        if not bool(spec.get("runtime_supported", True)):
            continue

        # When dashboard has persisted providers, treat it as single source of truth.
        if has_runtime_source and provider_id not in runtime_map:
            continue

        runtime_item = runtime_map.get(provider_id, {})
        if isinstance(runtime_item, dict) and runtime_item.get("enabled") is False:
            continue

        api_key = _load_provider_api_key(provider_id)

        models = runtime_item.get("models") if isinstance(runtime_item, dict) else None
        if not isinstance(models, list) or not models:
            models = list(spec.get("models") or [])

        default_model = ""
        if isinstance(runtime_item, dict):
            default_model = str(runtime_item.get("default_model") or "").strip()
        if not default_model:
            default_model = str(spec.get("default_model") or "").strip()
        if not default_model and models:
            default_model = str(models[0])

        config: dict[str, Any] = {
            "default_model": default_model,
            "models": models,
        }

        if "base_url" in spec:
            if isinstance(runtime_item, dict) and runtime_item.get("base_url"):
                config["base_url"] = runtime_item.get("base_url")
            else:
                config["base_url"] = spec.get("base_url")

        if api_key is not None:
            config["api_key"] = api_key

        if "factory" in spec:
            config["factory"] = spec["factory"]
        if "extra_headers" in spec:
            config["extra_headers"] = deepcopy(spec["extra_headers"])

        providers[provider_id] = config

    for provider_id, item in runtime_map.items():
        if provider_id in providers:
            continue
        if not isinstance(item, dict):
            continue
        if str(item.get("type") or "") != "openai_compatible":
            continue
        if item.get("enabled") is False:
            continue

        models_raw = item.get("models") or []
        models = [str(m).strip() for m in models_raw if str(m or "").strip()]

        default_model = str(item.get("default_model") or "").strip()
        if not default_model and models:
            default_model = models[0]

        providers[provider_id] = {
            "default_model": default_model,
            "models": models,
            "api_key": _load_provider_api_key(provider_id),
            "base_url": str(item.get("base_url") or "").strip() or None,
            "factory": _openai_factory,
        }

    return providers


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
