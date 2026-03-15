from agent.providers.factory import (
    get_default_model_catalog,
    get_default_model_options,
)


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
