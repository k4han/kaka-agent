from typing import Callable

from langgraph.graph.state import CompiledStateGraph

# Type alias for custom graph builder function.
# It receives (llm, **kwargs) and returns a CompiledStateGraph.
# Common kwargs include: tools, system_prompt, agent_type, checkpointer.
GraphBuilder = Callable[..., CompiledStateGraph]
