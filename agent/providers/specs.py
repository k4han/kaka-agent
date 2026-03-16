"""Built-in provider specifications — static definitions used by dashboard and runtime."""

from importlib import import_module
from typing import Any

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_litellm import ChatLiteLLM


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
            "factory": lambda m, c: import_module("langchain_nvidia_ai_endpoints").ChatNVIDIA(
                model=m,
                api_key=c.get("api_key"),
                base_url=c.get("base_url"),
            ),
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
