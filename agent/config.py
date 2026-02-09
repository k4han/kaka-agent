from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from pydantic_settings import BaseSettings

# Load env từ file global
load_dotenv(Path.home() / ".local/share/envs/global.env")
load_dotenv()  # Load .env local nếu có


class Settings(BaseSettings):
    """Cấu hình ứng dụng"""

    # API Keys
    zai_api_key: Optional[str] = None
    openrouter_api_key: Optional[str] = None
    megallm_api_key: Optional[str] = None
    hf_token: Optional[str] = None
    gemini_api_key: Optional[str] = None
    mistral_api_key: Optional[str] = None
    opencode_api_key: Optional[str] = None
    nvidia_api_key: Optional[str] = None

    # Default settings
    default_model: str = "glm-4.7-flash"
    default_provider: str = "zai"
    recursion_limit: int = 100

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
