"""Tests for ProviderRegistry — runtime provider configuration management."""

import pytest

from agent.providers.registry import ProviderRegistry
from agent.providers.specs import get_builtin_provider_specs
from agent.services.config_store import ConfigStore
from agent.services.provider import services
from agent.services.secret_store import SecretStore


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_stores(tmp_path):
    config_store = ConfigStore(config_dir=str(tmp_path / "config"))
    secret_store = SecretStore(db_path=str(tmp_path / "data" / "secrets.db"))
    config_store.set_secret_store(secret_store)
    return config_store, secret_store


# ---------------------------------------------------------------------------
# Tests: no config_store (fallback to built-in specs)
# ---------------------------------------------------------------------------


def test_registry_no_config_store_returns_runtime_supported_builtins():
    registry = ProviderRegistry(config_store=None)
    providers = registry.get_providers_config()

    specs = get_builtin_provider_specs()
    expected_ids = {pid for pid, s in specs.items() if s.get("runtime_supported", True)}
    assert set(providers.keys()) == expected_ids


def test_registry_no_config_store_default_catalog_includes_builtin_models():
    registry = ProviderRegistry(config_store=None)
    catalog = registry.get_default_model_catalog(include_unconfigured=True)

    values = [item["value"] for item in catalog]
    assert any(v.startswith("zai/") for v in values)
    assert any(v.startswith("google/") for v in values)


def test_registry_no_config_store_dashboard_catalog_is_empty():
    """Dashboard catalog requires runtime map; without config_store it is empty."""
    registry = ProviderRegistry(config_store=None)
    catalog = registry.get_dashboard_configured_model_catalog()
    assert catalog == []


# ---------------------------------------------------------------------------
# Tests: get_providers_config merges built-in + runtime correctly
# ---------------------------------------------------------------------------


def test_registry_merges_builtin_provider_with_runtime_map(tmp_path):
    config_store, secret_store = _make_stores(tmp_path)
    config_store.set(
        "agent.providers",
        {
            "zai": {
                "type": "builtin",
                "provider_id": "zai",
                "builtin_key": "zai",
                "enabled": True,
                "models": ["glm-4.7-flash"],
            }
        },
    )
    config_store.set("agent.providers.zai.api_key", "test-zai-key")

    registry = ProviderRegistry(config_store=config_store)
    providers = registry.get_providers_config()

    assert "zai" in providers
    assert providers["zai"]["api_key"] == "test-zai-key"
    assert providers["zai"]["models"] == ["glm-4.7-flash"]


def test_registry_runtime_map_is_single_source_of_truth(tmp_path):
    """When a runtime map exists, only providers in it are returned (minus disabled)."""
    config_store, _ = _make_stores(tmp_path)
    config_store.set(
        "agent.providers",
        {
            "my-gateway": {
                "type": "openai_compatible",
                "provider_id": "my-gateway",
                "enabled": True,
                "models": ["gpt-4.1"],
                "base_url": "https://example.com/v1",
            }
        },
    )
    config_store.set("agent.providers.my-gateway.api_key", "gw-key")

    registry = ProviderRegistry(config_store=config_store)
    providers = registry.get_providers_config()

    assert set(providers.keys()) == {"my-gateway"}
    assert providers["my-gateway"]["api_key"] == "gw-key"
    assert providers["my-gateway"]["models"] == ["gpt-4.1"]


def test_registry_disabled_provider_excluded(tmp_path):
    config_store, _ = _make_stores(tmp_path)
    config_store.set(
        "agent.providers",
        {
            "zai": {
                "type": "builtin",
                "builtin_key": "zai",
                "enabled": False,
                "models": ["glm-4.7-flash"],
            },
            "my-gateway": {
                "type": "openai_compatible",
                "enabled": True,
                "models": ["gpt-4.1"],
                "base_url": "https://example.com/v1",
            },
        },
    )
    config_store.set("agent.providers.my-gateway.api_key", "gw-key")

    registry = ProviderRegistry(config_store=config_store)
    providers = registry.get_providers_config()

    assert "zai" not in providers
    assert "my-gateway" in providers


# ---------------------------------------------------------------------------
# Tests: API key loading
# ---------------------------------------------------------------------------


def test_registry_load_api_key_returns_none_without_config_store():
    registry = ProviderRegistry(config_store=None)
    assert registry._load_api_key("zai") is None


def test_registry_load_api_key_returns_stored_value(tmp_path):
    config_store, _ = _make_stores(tmp_path)
    config_store.set("agent.providers.zai.api_key", "my-secret-key")

    registry = ProviderRegistry(config_store=config_store)
    assert registry._load_api_key("zai") == "my-secret-key"


def test_registry_load_api_key_returns_none_for_empty_value(tmp_path):
    config_store, _ = _make_stores(tmp_path)
    config_store.set("agent.providers.zai.api_key", "   ")

    registry = ProviderRegistry(config_store=config_store)
    assert registry._load_api_key("zai") is None


# ---------------------------------------------------------------------------
# Tests: cache invalidation
# ---------------------------------------------------------------------------


def test_registry_invalidate_cache_resets_to_none():
    registry = ProviderRegistry(config_store=None)
    # Manually populate cache to simulate stale state
    registry._cache = {"zai": {"models": ["old-model"]}}
    assert registry._cache is not None

    registry.invalidate_cache()
    assert registry._cache is None


# ---------------------------------------------------------------------------
# Tests: dashboard catalog methods
# ---------------------------------------------------------------------------


def test_registry_dashboard_catalog_returns_configured_models(tmp_path):
    config_store, _ = _make_stores(tmp_path)
    config_store.set(
        "agent.providers",
        {
            "zai": {
                "type": "builtin",
                "provider_id": "zai",
                "builtin_key": "zai",
                "enabled": True,
                "models": ["glm-4.7-flash", "glm-4.5-flash"],
            }
        },
    )
    config_store.set("agent.providers.zai.api_key", "zai-key")

    registry = ProviderRegistry(config_store=config_store)
    catalog = registry.get_dashboard_configured_model_catalog()

    values = [item["value"] for item in catalog]
    assert "zai/glm-4.7-flash" in values
    assert "zai/glm-4.5-flash" in values


def test_registry_dashboard_options_returns_string_list(tmp_path):
    config_store, _ = _make_stores(tmp_path)
    config_store.set(
        "agent.providers",
        {
            "my-gw": {
                "type": "openai_compatible",
                "enabled": True,
                "models": ["model-a", "model-b"],
                "base_url": "https://example.com/v1",
            }
        },
    )
    config_store.set("agent.providers.my-gw.api_key", "sk-test")

    registry = ProviderRegistry(config_store=config_store)
    options = registry.get_dashboard_configured_model_options()

    assert options == ["my-gw/model-a", "my-gw/model-b"]
