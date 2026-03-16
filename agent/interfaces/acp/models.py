"""ACP request/response Pydantic models."""

from typing import Any

from pydantic import BaseModel


class NewSessionRequest(BaseModel):
    cwd: str = "."
    proxy_session_id: str = ""


class PromptRequest(BaseModel):
    text: str


class SetConfigOptionRequest(BaseModel):
    config_id: str
    value: Any
