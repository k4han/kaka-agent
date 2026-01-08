from typing import List, Optional

from langchain_community.agent_toolkits import FileManagementToolkit
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from agent.core.nodes import create_llm_call, create_tool_node, should_continue
from agent.core.state import AgentState
from agent.providers import create_llm


def get_default_tools(root_dir: str):
    """Lấy danh sách tools mặc định

    Args:
        root_dir: Thư mục gốc cho file management

    Returns:
        List các tools
    """
    # File management tools
    tools = FileManagementToolkit(root_dir=root_dir).get_tools()

    # Import bash tools
    try:
        from agent.tools.bash import (
            close_terminal_sessions,
            create_terminal_session,
            execute_terminal_command,
            get_session_output,
            list_terminal_sessions,
        )
        tools.extend([
            create_terminal_session,
            execute_terminal_command,
            get_session_output,
            list_terminal_sessions,
            close_terminal_sessions,
        ])
        from agent.tools import load_skill, unload_skill
        tools.append(load_skill)
        tools.append(unload_skill)
    except ImportError as e:
        print(f"ImportError: {e}")
        pass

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
