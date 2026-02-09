from typing import List, Optional

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from agent.core.nodes import create_llm_call, create_tool_node, should_continue
from agent.core.state import AgentState
from agent.instructions import AgentType
from agent.providers import create_llm


def get_default_tools(root_dir: str, provider: str = None, model: str = None):
    """Get default tools list

    Args:
        root_dir: Root directory for file management and bash
        provider: LLM provider để truyền cho TaskToolkit
        model: Tên model để truyền cho TaskToolkit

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

    # Skill tools
    try:
        from agent.tools.skill import SkillToolkit
        tools.extend(SkillToolkit(working_dir=root_dir).get_tools())
    except ImportError as e:
        print(f"SkillToolkit ImportError: {e}")

    # Web tools
    try:
        from agent.tools.web import WebToolkit
        tools.extend(WebToolkit().get_tools())
    except ImportError as e:
        print(f"WebToolkit ImportError: {e}")

    # Code execution tools
    try:
        from agent.tools.code import CodeExecutionToolkit
        tools.extend(CodeExecutionToolkit(working_dir=root_dir).get_tools())
    except ImportError as e:
        print(f"CodeExecutionToolkit ImportError: {e}")

    # Task delegation tools (sub-agent dùng cùng provider/model)
    try:
        from agent.tools.tasks import TaskToolkit
        tools.extend(TaskToolkit(provider=provider, model=model, root_dir=root_dir).get_tools())
    except ImportError as e:
        print(f"TaskToolkit ImportError: {e}")

    return tools


def build_graph(
    provider: Optional[str] = None,
    model: Optional[str] = None,
    tools: Optional[List] = None,
    system_prompt: Optional[str] = None,
    agent_type: AgentType = AgentType.CODING,
    checkpointer=None,
):
    """Core graph builder — tạo và compile một agent graph cơ bản.

    Đây là hàm nền tảng để tạo mọi loại agent graph (main agent,
    sub-agent, specialized agent...). Các hàm cấp cao hơn như
    create_agent() gọi hàm này bên trong.

    Args:
        provider: Nhà cung cấp LLM (zai, openrouter, megallm, google)
        model: Tên model cụ thể
        tools: Danh sách tools. Mặc định [] (không có tools)
        system_prompt: System prompt tùy chỉnh. Nếu None, dùng template theo agent_type
        agent_type: Loại agent — chọn template prompt (CODING, PERSONAL_ASSISTANT, DOCS_GEN)
        checkpointer: Checkpointer cho LangGraph. Mặc định InMemorySaver

    Returns:
        Compiled LangGraph agent
    """
    checkpointer = checkpointer or InMemorySaver()

    llm = create_llm(provider=provider, model=model)

    tools = tools or []
    tools_by_name = {tool.name: tool for tool in tools}
    llm_with_tools = llm.bind_tools(tools)

    llm_call = create_llm_call(
        llm_with_tools, system_prompt=system_prompt, agent_type=agent_type
    )
    tool_node = create_tool_node(tools_by_name)

    builder = StateGraph(AgentState)

    builder.add_node("llm_call", llm_call)
    builder.add_node("tool_node", tool_node)

    builder.add_edge(START, "llm_call")
    builder.add_conditional_edges("llm_call", should_continue, ["tool_node", END])
    builder.add_edge("tool_node", "llm_call")

    return builder.compile(checkpointer=checkpointer)


def create_agent(
    provider: Optional[str] = None,
    model: Optional[str] = None,
    tools: Optional[List] = None,
    root_dir: str = ".",
    agent_type: AgentType = AgentType.CODING,
    checkpointer=None,
):
    """Tạo main agent với default tools.

    Wrapper trên build_graph() — tự động load default tools nếu không
    truyền tools tùy chỉnh.

    Args:
        provider: Nhà cung cấp LLM (zai, openrouter, megallm, google)
        model: Tên model cụ thể
        tools: Danh sách tools tùy chỉnh. Nếu None sẽ dùng default tools
        root_dir: Thư mục gốc cho file management tools
        agent_type: Loại agent (CODING, PERSONAL_ASSISTANT, DOCS_GEN)
        checkpointer: Checkpointer cho LangGraph. Mặc định InMemorySaver

    Returns:
        Compiled LangGraph agent
    """
    if tools is None:
        tools = get_default_tools(root_dir, provider=provider, model=model)

    return build_graph(
        provider=provider,
        model=model,
        tools=tools,
        agent_type=agent_type,
        checkpointer=checkpointer,
    )
