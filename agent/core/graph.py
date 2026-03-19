import logging
from typing import Any, Dict, List, Optional

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from agent.core.checkpointer import create_checkpointer
from agent.core.graph_types import GraphBuilder
from agent.core.state import AgentState
from agent.instructions import AgentType
from agent.utils.runtime_context import AgentRuntimeContext


def default_graph_builder(
    llm=None,
    tools: Optional[List] = None,
    system_prompt: Optional[str] = None,
    agent_type: AgentType = AgentType.CODING,
    checkpointer=None,
    **kwargs,
) -> CompiledStateGraph:
    """Default graph builder — topology: START → llm_call ↔ tool_node → END."""
    from agent.core.nodes import create_llm_call, create_tool_node, should_continue

    if checkpointer is None:
        checkpointer = create_checkpointer()

    tools = tools or []
    tools_by_name = {tool.name: tool for tool in tools}

    llm_call = create_llm_call(tools, system_prompt=system_prompt, agent_type=agent_type)
    tool_node = create_tool_node(tools_by_name)

    builder = StateGraph(AgentState, context_schema=AgentRuntimeContext)
    builder.add_node("llm_call", llm_call)
    builder.add_node("tool_node", tool_node)
    builder.add_edge(START, "llm_call")
    builder.add_conditional_edges("llm_call", should_continue, ["tool_node", END])
    builder.add_edge("tool_node", "llm_call")

    return builder.compile(checkpointer=checkpointer)


GRAPH_BUILDERS: Dict[str, GraphBuilder] = {
    "default": default_graph_builder,
}

logger = logging.getLogger(__name__)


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
        logger.warning("Graph builder '%s' not found. Using default.", name)
        return default_graph_builder

    return GRAPH_BUILDERS[name]


def create_agent(
    llm: Any = None,
    tools: Optional[List] = None,
    system_prompt: Optional[str] = None,
    agent_type: AgentType = AgentType.PERSONAL_ASSISTANT,
    graph_builder: Optional[GraphBuilder] = None,
    checkpointer=None,
):
    """Create main agent — entry point to initialize agent.

    This function expects dependecies (llm and tools) to be injected from the outside.

    Args:
        llm: Instantiated LLM block
        tools: Custom tool list. If None, empty list is used.
        system_prompt: Custom system prompt. If None, use template based on agent_type
        agent_type: Agent type (CODING, PERSONAL_ASSISTANT, DOCS_GEN)
        graph_builder: Custom graph builder function. If None, use default_graph_builder.
            Must accept (llm, **kwargs) -> CompiledStateGraph.
            kwargs will contain: tools, system_prompt, agent_type, checkpointer.
        checkpointer: LangGraph checkpointer. Default from settings.

    Returns:
        Compiled LangGraph agent
    """
    if graph_builder is None:
        builder = default_graph_builder
    else:
        builder = graph_builder

    return builder(
        llm=llm,
        tools=tools or [],
        system_prompt=system_prompt,
        agent_type=agent_type,
        checkpointer=checkpointer,
    )
