"""Dashboard schemas — Pydantic models for request/response bodies."""

from typing import Any, Optional

from pydantic import BaseModel


class LoginRequest(BaseModel):
    """Login request."""
    username: str
    password: str


class ChangePasswordRequest(BaseModel):
    """Change password request."""
    old_password: str
    new_password: str


class ConfigUpdateRequest(BaseModel):
    """Request model for config updates."""
    key: str
    value: Any


class ModelCatalogUpdateRequest(BaseModel):
    """Request model for replacing model catalog list."""
    models: list[Any]


class ProviderCreateRequest(BaseModel):
    """Request model for creating a provider entry from dashboard."""

    type: str
    provider_id: Optional[str] = None
    builtin_key: Optional[str] = None
    display_name: Optional[str] = None
    base_url: Optional[str] = None
    api_key: Optional[str] = None
    models: list[str] = []
    enabled: bool = True


class ProviderUpdateRequest(BaseModel):
    """Request model for updating an existing provider entry."""

    type: Optional[str] = None
    display_name: Optional[str] = None
    base_url: Optional[str] = None
    api_key: Optional[str] = None
    models: Optional[list[str]] = None
    enabled: Optional[bool] = None


class ConfigBatchUpdateRequest(BaseModel):
    """Request model for batch config update."""
    updates: list[ConfigUpdateRequest]


class OpenAICompatibleModelFetchRequest(BaseModel):
    """Request model for fetching model ids from OpenAI-compatible endpoint."""

    base_url: str
    api_key: Optional[str] = None


class BotActionResponse(BaseModel):
    """Response model for bot actions."""
    name: str
    status: str
    error: Optional[str] = None
    message: str


class HealthResponse(BaseModel):
    """Health check response."""
    status: str
    version: str


class ScheduleCreateRequest(BaseModel):
    """Request model for creating a schedule."""
    user_id: str = "dashboard"
    interface_type: str = "telegram"
    chat_id: str = ""
    task: str
    schedule_type: str  # "cron", "interval", "once"
    schedule_params: dict  # {"hour": 8, "minute": 0} / {"minutes": 30} / {"delay_minutes": 5}
    description: str = ""


class ChatMessageRequest(BaseModel):
    """Dashboard chat message request."""
    text: str
