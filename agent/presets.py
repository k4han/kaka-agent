"""Preset agent factories — convenience functions cho các loại agent phổ biến."""

from typing import List, Optional

from agent.core.graph import create_agent
from agent.instructions import AgentType


def kaka_agent(
    provider: Optional[str] = None,
    model: Optional[str] = None,
    tools: Optional[List] = None,
    root_dir: str = ".",
    checkpointer=None,
):
    """Tạo coding agent — chuyên fix bugs, viết code, tự động hóa."""
    return create_agent(
        provider=provider,
        model=model,
        tools=tools,
        root_dir=root_dir,
        agent_type=AgentType.CODING,
        checkpointer=checkpointer,
    )


def assistant_agent(
    provider: Optional[str] = None,
    model: Optional[str] = None,
    tools: Optional[List] = None,
    root_dir: str = ".",
    checkpointer=None,
):
    """Tạo personal assistant agent — trợ lý cá nhân đa năng."""
    return create_agent(
        provider=provider,
        model=model,
        tools=tools,
        root_dir=root_dir,
        agent_type=AgentType.PERSONAL_ASSISTANT,
        checkpointer=checkpointer,
    )


def docs_agent(
    provider: Optional[str] = None,
    model: Optional[str] = None,
    tools: Optional[List] = None,
    root_dir: str = ".",
    checkpointer=None,
):
    """Tạo documentation agent — chuyên xây dựng tài liệu Markdown phân cấp."""
    return create_agent(
        provider=provider,
        model=model,
        tools=tools,
        root_dir=root_dir,
        agent_type=AgentType.DOCS_GEN,
        checkpointer=checkpointer,
    )
