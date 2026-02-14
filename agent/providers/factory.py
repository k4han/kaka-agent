from typing import Optional

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_litellm import ChatLiteLLM
from langchain_openai import ChatOpenAI

from agent.config import settings


def create_llm(provider: Optional[str] = None, model: Optional[str] = None):
    """Factory để tạo LLM instance

    Args:
        provider: Nhà cung cấp LLM (zai, openrouter, megallm, google)
        model: Tên model cụ thể

    Returns:
        LLM instance
    """
    provider = provider or settings.default_provider

    # Default factory cho OpenAI-compatible providers
    def _openai_factory(m, c):
        return ChatOpenAI(
            model=m,
            api_key=c["api_key"],
            base_url=c.get("base_url"),
        )

    providers_config = {
        "zai": {
            "default_model": "glm-4.7-flash",
            "api_key": settings.zai_api_key,
            "base_url": "https://api.z.ai/api/paas/v4/",
        },
        "openrouter": {
            "default_model": "x-ai/grok-4.1-fast",
            "api_key": settings.openrouter_api_key,
            "base_url": "https://openrouter.ai/api/v1/",
        },
        "megallm": {
            "default_model": "qwen/qwen3-next-80b-a3b-instruct",
            "api_key": settings.megallm_api_key,
            "base_url": "https://ai.megallm.io/v1",
        },
        "google": {
            "default_model": "gemini-2.5-flash",
            "api_key": settings.gemini_api_key,
            "factory": lambda m, c: ChatGoogleGenerativeAI(
                model=m, google_api_key=c["api_key"],
            ),
        },
        "mistral": {
            "default_model": "devstral-2512",
            "api_key": settings.mistral_api_key,
            "base_url": "https://api.mistral.ai/v1/",
        },
        "copilot": {
            "default_model": "github_copilot/gpt-5-mini",
            "extra_headers": {
                "editor-version": "vscode/1.85.1",
                "Copilot-Integration-Id": "vscode-chat"
            },
            "factory": lambda m, c: ChatLiteLLM(
                model=m, extra_headers=c.get("extra_headers", {}),
            ),
        },
        "opencode": {
            "default_model": "kimi-k2.5-free",
            "api_key": settings.opencode_api_key,
            "base_url": "https://opencode.ai/zen/v1",
        },
        "nvidia": {
            "default_model": "minimaxai/minimax-m2.1",
            "api_key": settings.nvidia_api_key,
            "base_url": "https://integrate.api.nvidia.com/v1",
        }
    }

    if provider not in providers_config:
        raise ValueError(f"Provider '{provider}' không được hỗ trợ. "
                        f"Các provider hợp lệ: {list(providers_config.keys())}")

    config = providers_config[provider]
    model_name = model or config["default_model"]

    # Dùng factory riêng nếu provider có, ngược lại dùng OpenAI default
    factory_fn = config.get("factory", _openai_factory)
    return factory_fn(model_name, config)
