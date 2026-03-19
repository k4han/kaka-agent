from agent.services.provider import services

from agent.providers.factory import (
    get_dashboard_configured_model_options,
    get_providers_config,
)
from agent.services.core.config_store import ConfigStore


def test_dashboard_configured_model_options_only_uses_agent_providers(tmp_path):
    services.reset()

    config_store = ConfigStore(db_path=str(tmp_path / "data" / "config.db"))

    services.register(ConfigStore, config_store)

    config_store.set(
        "agent.providers",
        {
            "zai": {
                "type": "builtin",
                "provider_id": "zai",
                "builtin_key": "zai",
                "enabled": True,
                "models": ["glm-4.7-flash"],
            },
            "my-gateway": {
                "type": "openai_compatible",
                "provider_id": "my-gateway",
                "enabled": True,
                "models": ["gpt-4.1", "gpt-4.1-mini"],
                "base_url": "https://example.com/v1",
            },
            "disabled-gw": {
                "type": "openai_compatible",
                "provider_id": "disabled-gw",
                "enabled": False,
                "models": ["ignored-model"],
                "base_url": "https://example.com/v1",
            },
        },
    )

    # Make configured providers pass "configured" filtering.
    config_store.set("agent.providers.zai.api_key", "zai-key")
    config_store.set("agent.providers.my-gateway.api_key", "gw-key")

    options = get_dashboard_configured_model_options()

    assert options == [
        "zai/glm-4.7-flash",
        "my-gateway/gpt-4.1",
        "my-gateway/gpt-4.1-mini",
    ]

    services.reset()


def test_runtime_provider_registry_uses_agent_providers_as_source_when_present(tmp_path):
    services.reset()

    config_store = ConfigStore(db_path=str(tmp_path / "data" / "config.db"))

    services.register(ConfigStore, config_store)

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

    providers = get_providers_config()

    assert set(providers.keys()) == {"my-gateway"}

    services.reset()
