from typing import List, Optional

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from agent.core.nodes import create_llm_call, create_tool_node, should_continue
from agent.core.state import AgentState
from agent.providers import create_llm


def get_default_tools(root_dir: str):
    """Get default tools list

    Args:
        root_dir: Root directory for file management and bash

    Returns:
        List of tools
    """
    tools = []

    # File management tools
    try:
        from agent.tools.file import FileToolkit
        tools.extend(FileToolkit(working_dir=root_dir).get_tools())
    except ImportError as e:
        print(f"FileToolkit ImportError: {e}")

    # Bash terminal tools
    try:
        from agent.tools.bash import BashToolkit
        tools.extend(BashToolkit(working_dir=root_dir).get_tools())
    except ImportError as e:
        print(f"BashToolkit ImportError: {e}")

    # Skill loader
    try:
        from agent.tools import load_skill
        tools.append(load_skill)
    except ImportError as e:
        print(f"load_skill ImportError: {e}")

    # Web tools
    try:
        from agent.tools.web import WebToolkit
        tools.extend(WebToolkit().get_tools())
    except ImportError as e:
        print(f"WebToolkit ImportError: {e}")

    # Tasl tools
    try:
        from agent.tools.task import task
        tools.append(task)
    except ImportError as e:
        print(f"task ImportError: {e}")
    return tools


def create_agent(
    provider: Optional[str] = None,
    model: Optional[str] = None,
    tools: Optional[List] = None,
    root_dir: str = ".",
    checkpointer=None,
):
    """Tạo và compile agent graph

    Args:
        provider: Nhà cung cấp LLM (zai, openrouter, megallm, google)
        model: Tên model cụ thể
        tools: Danh sách tools tùy chỉnh. Nếu None sẽ dùng default tools
        root_dir: Thư mục gốc cho file management tools
        checkpointer: Checkpointer cho LangGraph. Mặc định InMemorySaver

    Returns:
        Compiled LangGraph agent
    """
    checkpointer = checkpointer or InMemorySaver()

    # Tạo LLM
    llm = create_llm(provider=provider, model=model)

    # Lấy tools
    if tools is None:
        tools = get_default_tools(root_dir)

    tools_by_name = {tool.name: tool for tool in tools}
    llm_with_tools = llm.bind_tools(tools)

    # Tạo nodes
    llm_call = create_llm_call(llm_with_tools)
    tool_node = create_tool_node(tools_by_name)

    # Build graph
    builder = StateGraph(AgentState)

    builder.add_node("llm_call", llm_call)
    builder.add_node("tool_node", tool_node)

    builder.add_edge(START, "llm_call")
    builder.add_conditional_edges("llm_call", should_continue, ["tool_node", END])
    builder.add_edge("tool_node", "llm_call")

    return builder.compile(checkpointer=checkpointer)
