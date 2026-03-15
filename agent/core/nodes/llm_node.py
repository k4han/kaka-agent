from typing import Optional

from langchain_core.messages import SystemMessage
from langgraph.runtime import Runtime

from agent.core.llm_cache import get_llm
from agent.core.runtime_context import (
    AgentRuntimeContext,
    get_model_from_runtime,
    get_provider_from_runtime,
)
from agent.core.state import AgentState
from agent.instructions import AgentType, get_system_instruction
from agent.instructions.environment import get_dynamic_context


def create_llm_call(
    tools,
    system_prompt: Optional[str] = None,
    agent_type: AgentType = AgentType.CODING,
):
    """Create runtime LLM call node with tools bound per request.

    Args:
        tools: Tool list used for LLM binding
        system_prompt: Custom system prompt. If None, uses default system instruction.
        agent_type: Agent type — used when system_prompt is None to select template.

    Returns:
        Function node cho LangGraph
    """
    def llm_call(
        state: AgentState,
        runtime: Runtime[AgentRuntimeContext],
    ):
        """LLM decides whether to call a tool or not"""
        if system_prompt is not None:
            system_message = system_prompt
        else:
            system_message = get_system_instruction(
                state["working_dir"], agent_type=agent_type
            )

        # Append dynamic context (current time)
        system_message += get_dynamic_context()

        provider = get_provider_from_runtime(runtime)
        model = get_model_from_runtime(runtime)
        llm_with_tools = get_llm(provider=provider, model=model).bind_tools(tools)
        result = llm_with_tools.invoke(
            [SystemMessage(content=system_message)] + state["messages"]
        )

        return {"messages": [result]}

    return llm_call
