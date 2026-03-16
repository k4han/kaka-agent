import sys
import types

import pytest

from agent.providers.factory import (
    create_llm,
    get_default_model_catalog,
    get_default_model_options,
)


def test_create_llm_infers_provider_from_legacy_model_hint(monkeypatch):
    created = {}

    class _DummyNvidiaLLM:
        def __init__(self, model=None, api_key=None, base_url=None, **kwargs):
            created["model"] = model
            created["api_key"] = api_key
            created["base_url"] = base_url

    dummy_module = types.SimpleNamespace(ChatNVIDIA=_DummyNvidiaLLM)
    monkeypatch.setitem(sys.modules, "langchain_nvidia_ai_endpoints", dummy_module)

    # Legacy hint where provider part is actually model vendor prefix.
    _ = create_llm(model="minimaxai/minimax-m2.5")

    assert created["model"] == "minimaxai/minimax-m2.5"


def test_default_model_options_prefix_provider_even_with_nested_model_ids():
    options = get_default_model_options(
        include_unconfigured=True,
        configured_models=[
            "openrouter/x-ai/grok-4.1-fast",
            "megallm/qwen/qwen3-next-80b-a3b-instruct",
            "zai/glm-4.7-flash",
        ],
    )

    assert "openrouter/x-ai/grok-4.1-fast" in options
    assert "megallm/qwen/qwen3-next-80b-a3b-instruct" in options
    assert "zai/glm-4.7-flash" in options


def test_catalog_normalizes_configured_models_and_filters_disabled():
    configured_models = [
        "zai/glm-4.7-flash",
        {"provider": "zai", "model": "glm-4.5-flash", "enabled": True},
        {"value": "openrouter/x-ai/grok-4.1-fast", "enabled": True},
        {"value": "openrouter/openai/gpt-5-mini", "enabled": False},
    ]

    catalog = get_default_model_catalog(
        configured_models=configured_models,
        include_unconfigured=True,
    )

    values = [item["value"] for item in catalog]
    assert "zai/glm-4.7-flash" in values
    assert "zai/glm-4.5-flash" in values
    assert "openrouter/x-ai/grok-4.1-fast" in values
    assert "openrouter/openai/gpt-5-mini" not in values


def test_create_llm_rejects_provider_with_empty_model_config(monkeypatch):
    monkeypatch.setattr(
        "agent.providers.factory.get_providers_config",
        lambda: {
            "empty": {
                "default_model": "",
                "models": [],
            }
        },
    )

    with pytest.raises(ValueError, match="no model configured"):
        create_llm(provider="empty", model="   ")
