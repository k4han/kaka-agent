import logging
from typing import Dict, List, Optional

from agent.core.graph_types import GraphBuilder
from agent.graphs.default import default_graph_builder
from agent.instructions import AgentType
from agent.providers import create_llm
from agent.tools.loader import get_default_tools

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
    provider: Optional[str] = None,
    model: Optional[str] = None,
    tools: Optional[List] = None,
    root_dir: str = ".",
    system_prompt: Optional[str] = None,
    agent_type: AgentType = AgentType.PERSONAL_ASSISTANT,
    graph_builder: Optional[GraphBuilder] = None,
    checkpointer=None,
):
    """Create main agent — entry point to initialize agent.

    Automatically loads default tools if custom tools are not provided.
    Supports custom graph builder to change agent graph topology.

    Args:
        provider: LLM provider (zai, openrouter, megallm, google)
        model: Specific model name (can be format "provider/model")
        tools: Custom tool list. If None, use default tools
            (only when using default_graph_builder)
        root_dir: Root directory for file management tools
        system_prompt: Custom system prompt. If None, use template based on agent_type
        agent_type: Agent type (CODING, PERSONAL_ASSISTANT, DOCS_GEN)
        graph_builder: Custom graph builder function. If None, use default_graph_builder.
            Must accept (llm, **kwargs) -> CompiledStateGraph.
            kwargs will contain: tools, system_prompt, agent_type, checkpointer.
        checkpointer: LangGraph checkpointer. Default from settings.

    Returns:
        Compiled LangGraph agent
    """
    # Simply delegate to the builder, but handle default tools logic here
    # or should default tools logic be inside the builder?
    # Original logic: only load default tools if tools is None AND using default builder?
    # Actually, create_agent is the high-level factory. It makes sense to prepare deps here.

    if graph_builder is None:
        if tools is None:
             tools = get_default_tools(
                 root_dir, 
                 provider=provider, 
                 model=model,
                 agent_factory=create_agent,
                 graph_builder_factory=get_graph_builder
             )
        builder = default_graph_builder
    else:
        builder = graph_builder

    # Note: If graph_builder is provided but tools is None, we pass [] (or None) to it.
    # The custom builder might handle defaults itself, or expect explicit tools.
    # For now, we only auto-load default tools for the default/implicit case.

    llm = create_llm(provider=provider, model=model)

    return builder(
        llm=llm,
        tools=tools or [],
        system_prompt=system_prompt,
        agent_type=agent_type,
        checkpointer=checkpointer,
    )
