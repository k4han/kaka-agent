"""Provider Registry — Runtime provider configuration management."""

from copy import deepcopy
from typing import Any, Optional

from agent.providers.specs import (  # noqa: F401
    get_builtin_provider_catalog,
    get_builtin_provider_specs,
)

# ---------------------------------------------------------------------------
# Shared helpers (also used by factory.py via import)
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# ProviderRegistry
# ---------------------------------------------------------------------------


class ProviderRegistry:
    """Manages runtime provider configurations by merging built-in specs
    with dashboard-persisted configs and secrets."""

    def __init__(self, config_store=None):
        self._config_store = config_store
        self._cache: Optional[dict[str, dict[str, Any]]] = None

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _load_runtime_provider_map(self) -> dict[str, dict[str, Any]]:
        """Read provider definitions persisted by dashboard."""
        if not self._config_store:
            return {}
        data = self._config_store.get("agent.providers")
        if isinstance(data, dict):
            result: dict[str, dict[str, Any]] = {}
            for pid, raw in data.items():
                if isinstance(raw, dict):
                    nid = str(pid or "").strip()
                    if nid:
                        result[nid] = deepcopy(raw)
            return result
        return {}

    def _load_api_key(self, provider_id: str) -> Optional[str]:
        """Read provider API key from config store."""
        if not self._config_store:
            return None
        value = self._config_store.get(f"agent.providers.{provider_id}.api_key")
        if value is None:
            return None
        normalized = str(value or "").strip()
        return normalized if normalized else None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_providers_config(self) -> dict[str, dict[str, Any]]:
        """Return merged provider configurations for runtime use."""
        specs = get_builtin_provider_specs()
        runtime_map = self._load_runtime_provider_map()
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

            api_key = self._load_api_key(provider_id)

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
                "api_key": self._load_api_key(provider_id),
                "base_url": str(item.get("base_url") or "").strip() or None,
            }

        return providers

    def get_dashboard_configured_model_catalog(
        self,
        include_unconfigured: bool = False,
    ) -> list[dict[str, Any]]:
        """Return model catalog sourced strictly from dashboard provider config."""
        runtime_map = self._load_runtime_provider_map()
        if not runtime_map:
            return []

        builtins = get_builtin_provider_specs()
        providers_config = self.get_providers_config()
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
        self,
        include_unconfigured: bool = False,
    ) -> list[str]:
        """Return provider/model options sourced strictly from dashboard provider config."""
        catalog = self.get_dashboard_configured_model_catalog(
            include_unconfigured=include_unconfigured,
        )
        return [str(item["value"]) for item in catalog if item.get("value")]

    def get_default_model_catalog(
        self,
        configured_models: Optional[list[str | dict[str, Any]]] = None,
        include_unconfigured: bool = False,
    ) -> list[dict[str, Any]]:
        """Return normalized model catalog for provider/model selection UIs."""
        providers_config = self.get_providers_config()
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
        self,
        include_unconfigured: bool = False,
        configured_models: Optional[list[str | dict[str, Any]]] = None,
    ) -> list[str]:
        """Return model options in provider/model format for ACP model selector."""
        catalog = self.get_default_model_catalog(
            configured_models=configured_models,
            include_unconfigured=include_unconfigured,
        )
        return [str(item["value"]) for item in catalog if item.get("value")]

    def invalidate_cache(self) -> None:
        """Clear cached config (call after dashboard updates)."""
        self._cache = None
