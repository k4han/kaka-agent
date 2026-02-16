from typing import Callable, Dict, List, Optional

from langchain_core.language_models import BaseChatModel
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from agent.core.checkpointer import create_checkpointer
from agent.core.nodes import create_llm_call, create_tool_node, should_continue
from agent.core.state import AgentState
from agent.instructions import AgentType
from agent.providers import create_llm

# Type alias cho custom graph builder function.
# Tối thiểu nhận (llm, **kwargs) -> CompiledStateGraph.
# default_graph_builder truyền: llm, tools, system_prompt, agent_type, checkpointer.
# Custom builder tự chọn nhận những gì cần từ kwargs.
GraphBuilder = Callable[..., CompiledStateGraph]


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

    # Schedule tools (tạo/xem/hủy lịch chạy tự động)
    try:
        from agent.tools.schedule import ScheduleToolkit
        tools.extend(ScheduleToolkit().get_tools())
    except ImportError as e:
        print(f"ScheduleToolkit ImportError: {e}")

    return tools


def default_graph_builder(
    llm: BaseChatModel,
    tools: Optional[List] = None,
    system_prompt: Optional[str] = None,
    agent_type: AgentType = AgentType.CODING,
    checkpointer=None,
    **kwargs,
) -> CompiledStateGraph:
    """Graph builder mặc định — topology: START → llm_call ↔ tool_node → END.

    Đây là graph builder tiêu chuẩn dùng cho hầu hết agent. Có thể thay thế
    bằng custom graph builder khác khi truyền vào create_agent(graph_builder=...).

    Custom graph builder chỉ cần nhận (llm, **kwargs) và trả về CompiledStateGraph.
    create_agent() sẽ truyền: llm, tools, system_prompt, agent_type, checkpointer.

    Args:
        llm: LLM instance đã được khởi tạo (BaseChatModel)
        tools: Danh sách tools. Mặc định [] (không có tools)
        system_prompt: System prompt tùy chỉnh. Nếu None, dùng template theo agent_type
        agent_type: Loại agent — chọn template prompt (CODING, PERSONAL_ASSISTANT, DOCS_GEN)
        checkpointer: Checkpointer cho LangGraph. Mặc định từ settings
            (SQLite). Truyền None để dùng config, hoặc truyền instance cụ thể.
        **kwargs: Bỏ qua — giữ tương thích khi được gọi với params thừa

    Returns:
        Compiled LangGraph agent
    """
    if checkpointer is None:
        checkpointer = create_checkpointer()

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


GRAPH_BUILDERS: Dict[str, GraphBuilder] = {
    "default": default_graph_builder,
}


def get_graph_builder(name: Optional[str] = None) -> GraphBuilder:
    """Retrieve a graph builder by name.

    Args:
        name: Name of the graph builder. If None, returns default_graph_builder.

    Returns:
        GraphBuilder function.
    """
    if not name:
        return default_graph_builder

    if name not in GRAPH_BUILDERS:
        # Fallback to default or raise error?
        # For now, let's fallback to default with a warning, or maybe just default.
        # But explicit configuration usually implies strictness.
        # Let's return default for robustness, but maybe log a warning if we had a logger.
        print(f"Warning: Graph builder '{name}' not found. Using default.")
        return default_graph_builder

    return GRAPH_BUILDERS[name]


# def build_graph(
#     provider: Optional[str] = None,
#     model: Optional[str] = None,
#     tools: Optional[List] = None,
#     system_prompt: Optional[str] = None,
#     agent_type: AgentType = AgentType.CODING,
#     checkpointer=None,
# ):
#     """Convenience wrapper — tạo LLM từ provider/model rồi gọi default_graph_builder.

#     Dùng chủ yếu bởi create_sub_agent() và các nơi cần tạo graph nhanh
#     mà không cần custom topology.

#     Args:
#         provider: Nhà cung cấp LLM (zai, openrouter, megallm, google)
#         model: Tên model cụ thể
#         tools: Danh sách tools. Mặc định [] (không có tools)
#         system_prompt: System prompt tùy chỉnh. Nếu None, dùng template theo agent_type
#         agent_type: Loại agent — chọn template prompt (CODING, PERSONAL_ASSISTANT, DOCS_GEN)
#         checkpointer: Checkpointer cho LangGraph. Mặc định InMemorySaver

#     Returns:
#         Compiled LangGraph agent
#     """
#     llm = create_llm(provider=provider, model=model)
#     return default_graph_builder(
#         llm=llm,
#         tools=tools,
#         system_prompt=system_prompt,
#         agent_type=agent_type,
#         checkpointer=checkpointer,
#     )


def create_agent(
    provider: Optional[str] = None,
    model: Optional[str] = None,
    tools: Optional[List] = None,
    root_dir: str = ".",
    system_prompt: Optional[str] = None,
    agent_type: AgentType = AgentType.PERSONAL_ASSISTANT,
    graph_builder: Optional[GraphBuilder] = None,
    checkpointer=None,
):
    """Tạo main agent — entry point chính để khởi tạo agent.

    Tự động load default tools nếu không truyền tools tùy chỉnh.
    Hỗ trợ custom graph builder để thay đổi topology của agent graph.

    Args:
        provider: Nhà cung cấp LLM (zai, openrouter, megallm, google)
        model: Tên model cụ thể (có thể là format "provider/model")
        tools: Danh sách tools tùy chỉnh. Nếu None sẽ dùng default tools
            (chỉ khi dùng default_graph_builder)
        root_dir: Thư mục gốc cho file management tools
        system_prompt: System prompt tùy chỉnh. Nếu None, dùng template theo agent_type
        agent_type: Loại agent (CODING, PERSONAL_ASSISTANT, DOCS_GEN)
        graph_builder: Custom graph builder function. Nếu None, dùng default_graph_builder.
            Chỉ cần nhận (llm, **kwargs) -> CompiledStateGraph.
            kwargs sẽ chứa: tools, system_prompt, agent_type, checkpointer.
        checkpointer: Checkpointer cho LangGraph. Mặc định từ settings.

    Returns:
        Compiled LangGraph agent
    """
    # Chỉ load default tools khi dùng default builder và không truyền tools
    if graph_builder is None and tools is None:
        tools = get_default_tools(root_dir, provider=provider, model=model)

    llm = create_llm(provider=provider, model=model)
    builder = graph_builder or default_graph_builder

    return builder(
        llm=llm,
        tools=tools or [],
        system_prompt=system_prompt,
        agent_type=agent_type,
        checkpointer=checkpointer,
    )
