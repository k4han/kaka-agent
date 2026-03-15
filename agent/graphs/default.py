from typing import List, Optional

from langchain_core.language_models import BaseChatModel
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from agent.core.checkpointer import create_checkpointer
from agent.core.nodes import create_llm_call, create_tool_node, should_continue
from agent.core.runtime_context import AgentRuntimeContext
from agent.core.state import AgentState
from agent.instructions import AgentType


def default_graph_builder(
    llm: BaseChatModel,
    tools: Optional[List] = None,
    system_prompt: Optional[str] = None,
    agent_type: AgentType = AgentType.CODING,
    checkpointer=None,
    **kwargs,
) -> CompiledStateGraph:
    """Default graph builder — topology: START → llm_call ↔ tool_node → END.

    This is the standard graph builder used for most agents. It can be replaced
    by a custom graph builder when calling create_agent(graph_builder=...).

    Custom graph builders only need to accept (llm, **kwargs) and return CompiledStateGraph.
    create_agent() will pass: llm, tools, system_prompt, agent_type, checkpointer.

    Args:
        llm: Initialized LLM instance (BaseChatModel)
        tools: List of tools. Default [] (no tools)
        system_prompt: Custom system prompt. If None, use template based on agent_type
        agent_type: Agent type — selects prompt template (CODING, PERSONAL_ASSISTANT, DOCS_GEN)
        checkpointer: LangGraph checkpointer. Default from settings
            (SQLite). Pass None to use config, or pass a specific instance.
        **kwargs: Ignored — kept for compatibility when called with extra params

    Returns:
        Compiled LangGraph agent
    """
    if checkpointer is None:
        checkpointer = create_checkpointer()

    tools = tools or []
    tools_by_name = {tool.name: tool for tool in tools}
    # Bind tools to LLM
    llm_with_tools = llm.bind_tools(tools)

    llm_call = create_llm_call(
        llm_with_tools, system_prompt=system_prompt, agent_type=agent_type
    )
    tool_node = create_tool_node(tools_by_name)

    builder = StateGraph(AgentState, context_schema=AgentRuntimeContext)

    builder.add_node("llm_call", llm_call)
    builder.add_node("tool_node", tool_node)

    builder.add_edge(START, "llm_call")
    builder.add_conditional_edges("llm_call", should_continue, ["tool_node", END])
    builder.add_edge("tool_node", "llm_call")

    return builder.compile(checkpointer=checkpointer)
