from typing import List

from pydantic import BaseModel, Field


class ExecuteCommandInput(BaseModel):
    session_id: str = Field(
        default="default",
        description="ID of the session. Auto-created if not exists. Defaults to 'default'."
    )
    command: str = Field(description="Command to execute")
    timeout: float = Field(default=5.0, description="Maximum wait time in seconds")
    wait_for_output: bool = Field(
        default=True,
        description="Whether to wait for output (False for background processes)"
    )


class GetSessionOutputInput(BaseModel):
    session_id: str = Field(description="ID of the session")
    timeout: float = Field(default=1.0, description="Time to wait for output in seconds")


class CloseSessionsInput(BaseModel):
    session_ids: List[str] = Field(
        default_factory=list,
        description="List of session IDs to close. Empty list closes all sessions."
    )
