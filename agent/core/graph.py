import logging
from typing import Any, Dict, List, Optional

from agent.core.graph_types import GraphBuilder
from agent.graphs.default import default_graph_builder
from agent.instructions import AgentType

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
