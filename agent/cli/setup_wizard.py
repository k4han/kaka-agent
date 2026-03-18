"""First-run setup wizard — interactive provider configuration.

Runs when no provider is configured in the database.
Uses questionary for a polished terminal UI.
"""

import logging

import questionary

from agent.providers.specs import get_builtin_provider_specs
from agent.services.core.config_store import ConfigStore

logger = logging.getLogger(__name__)


def needs_setup(config_store: ConfigStore) -> bool:
    """Return True only if zero enabled providers exist."""
    providers = config_store.get("agent.providers")
    if not providers or not isinstance(providers, dict):
        return True
    for cfg in providers.values():
        if isinstance(cfg, dict) and cfg.get("enabled", True):
            return False
    return True


def run_setup_wizard(config_store: ConfigStore) -> bool:
    """Run interactive first-run setup. Returns True if setup completed."""
    specs = get_builtin_provider_specs()
    runtime_providers = {
        pid: spec for pid, spec in specs.items()
        if spec.get("runtime_supported", True)
    }

    print()
    print("=" * 50)
    print("  Kaka-Agent — First Run Setup")
    print("=" * 50)
    print()
    print("No provider configured. Let's set one up.")
    print()

    # Step 1: Choose provider type
    setup_type = questionary.select(
        "How would you like to configure a provider?",
        choices=[
            questionary.Choice("Use a built-in provider (Z.AI, Google, Mistral, ...)", value="builtin"),
            questionary.Choice("Use an OpenAI-compatible endpoint (custom URL)", value="openai_compatible"),
            questionary.Choice("Skip setup — I'll configure later via dashboard", value="skip"),
        ],
    ).ask()

    if setup_type is None or setup_type == "skip":
        print()
        print("Setup skipped. Configure providers at http://localhost:8000 after startup.")
        print()
        return False

    if setup_type == "builtin":
        return _setup_builtin(config_store, runtime_providers)
    else:
        return _setup_openai_compatible(config_store)


def _setup_builtin(config_store: ConfigStore, runtime_providers: dict) -> bool:
    """Setup a built-in provider."""
    choices = [
        questionary.Choice(
            f"{spec['display_name']} — {spec.get('default_model', 'N/A')}",
            value=pid,
        )
        for pid, spec in runtime_providers.items()
    ]

    provider_id = questionary.select(
        "Select a provider:",
        choices=choices,
    ).ask()

    if provider_id is None:
        return False

    spec = runtime_providers[provider_id]

    api_key = questionary.password(
        f"Enter API key for {spec['display_name']}:",
        validate=lambda v: len(v.strip()) > 0 or "API key cannot be empty",
    ).ask()

    if api_key is None:
        return False
    api_key = api_key.strip()

    # Choose default model
    models = spec.get("models", [])
    default_model = spec.get("default_model", "")
    if models and len(models) > 1:
        selected_model = questionary.select(
            "Select default model:",
            choices=models,
            default=default_model if default_model in models else None,
        ).ask()
        if selected_model is None:
            return False
        default_model = selected_model
    elif models:
        default_model = models[0]

    # Save to config
    provider_config = {
        "type": "builtin",
        "provider_id": provider_id,
        "builtin_key": provider_id,
        "display_name": spec["display_name"],
        "base_url": spec.get("base_url"),
        "models": models,
        "default_model": default_model,
        "enabled": True,
        "runtime_supported": True,
    }

    config_store.set(f"agent.providers.{provider_id}", provider_config)
    config_store.set(f"agent.providers.{provider_id}.api_key", api_key)

    # Set as default model
    full_model = f"{provider_id}/{default_model}"
    config_store.set("agent.default_model", full_model)

    print()
    print(f"  Provider: {spec['display_name']}")
    print(f"  Default model: {full_model}")
    print(f"  API key: {'*' * (len(api_key) - 4)}{api_key[-4:]}")
    print()
    print("Setup complete!")
    print()
    return True


def _setup_openai_compatible(config_store: ConfigStore) -> bool:
    """Setup a custom OpenAI-compatible provider."""
    provider_id = questionary.text(
        "Provider ID (short name, e.g. 'my-gateway'):",
        validate=lambda v: len(v.strip()) > 0 or "Cannot be empty",
    ).ask()

    if provider_id is None:
        return False
    provider_id = provider_id.strip().lower().replace(" ", "-")

    display_name = questionary.text(
        "Display name:",
        default=provider_id,
    ).ask()

    if display_name is None:
        return False

    base_url = questionary.text(
        "Base URL (e.g. https://api.example.com/v1):",
        validate=lambda v: v.strip().startswith(("http://", "https://")) or "Must start with http:// or https://",
    ).ask()

    if base_url is None:
        return False
    base_url = base_url.strip().rstrip("/")

    api_key = questionary.password(
        "API key:",
        validate=lambda v: len(v.strip()) > 0 or "API key cannot be empty",
    ).ask()

    if api_key is None:
        return False
    api_key = api_key.strip()

    models_input = questionary.text(
        "Model names (comma-separated, e.g. 'gpt-4.1,gpt-4.1-mini'):",
        validate=lambda v: len(v.strip()) > 0 or "At least one model required",
    ).ask()

    if models_input is None:
        return False

    models = [m.strip() for m in models_input.split(",") if m.strip()]
    if not models:
        print("No valid models provided.")
        return False

    default_model = models[0]
    if len(models) > 1:
        selected = questionary.select(
            "Select default model:",
            choices=models,
        ).ask()
        if selected is not None:
            default_model = selected

    # Save
    provider_config = {
        "type": "openai_compatible",
        "provider_id": provider_id,
        "display_name": display_name,
        "base_url": base_url,
        "models": models,
        "default_model": default_model,
        "enabled": True,
        "runtime_supported": True,
    }

    config_store.set(f"agent.providers.{provider_id}", provider_config)
    config_store.set(f"agent.providers.{provider_id}.api_key", api_key)

    full_model = f"{provider_id}/{default_model}"
    config_store.set("agent.default_model", full_model)

    print()
    print(f"  Provider: {display_name}")
    print(f"  Base URL: {base_url}")
    print(f"  Models: {', '.join(models)}")
    print(f"  Default: {full_model}")
    print()
    print("Setup complete!")
    print()
    return True
