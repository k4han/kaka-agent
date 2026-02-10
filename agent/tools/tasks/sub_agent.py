from typing import List, Optional

from agent.core.graph import create_agent


def create_sub_agent(
    provider: Optional[str] = None,
    model: Optional[str] = None,
    tools: Optional[List] = None,
    system_prompt: Optional[str] = None,
):
    """Tạo sub-agent graph nhẹ cho việc ủy quyền task.

    Sử dụng create_agent() từ core.
    """
    return create_agent(
        provider=provider,
        model=model,
        tools=tools,
        system_prompt=system_prompt,
    )
