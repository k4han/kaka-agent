from typing import Optional

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_litellm import ChatLiteLLM
from langchain_openai import ChatOpenAI

from agent.config import settings


def create_llm(provider: Optional[str] = None, model: Optional[str] = None):
    """Factory to create LLM instance

    Args:
        provider: LLM provider (zai, openrouter, megallm, google)
        model: Specific model name (can be in "provider/model" format)

    Returns:
        LLM instance
    """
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
        },
        "local": {
            "default_model": "qwen3.5",
            "api_key": "",
            "base_url": "http://localhost:8080/v1",
        }
    }

    if provider not in providers_config:
        raise ValueError(f"Provider '{provider}' is not supported. "
                        f"Valid providers: {list(providers_config.keys())}")

    config = providers_config[provider]
    # If model still None after all attempts (can't happen because settings.default_model), get provider default
    model_name = model or config["default_model"]

    # Use factory function if provider has one, otherwise use OpenAI default
    factory_fn = config.get("factory", _openai_factory)
    return factory_fn(model_name, config)
