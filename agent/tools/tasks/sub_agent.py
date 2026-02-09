from typing import List, Optional

from agent.core.graph import build_graph


def create_sub_agent(
    provider: Optional[str] = None,
    model: Optional[str] = None,
    tools: Optional[List] = None,
    system_prompt: Optional[str] = None,
):
    """Tạo sub-agent graph nhẹ cho việc ủy quyền task.

    Sử dụng build_graph() từ core — khác với main agent,
    sub-agent KHÔNG bao gồm delegate tool, tránh đệ quy
    vô hạn và circular import.

    Args:
        provider: LLM provider (dùng cùng với main agent nếu None)
        model: Tên model (dùng cùng với main agent nếu None)
        tools: Danh sách tools cho sub-agent
        system_prompt: System prompt tùy chỉnh cho sub-agent

    Returns:
        Compiled LangGraph sub-agent
    """
    return build_graph(
        provider=provider,
        model=model,
        tools=tools,
        system_prompt=system_prompt,
    )
