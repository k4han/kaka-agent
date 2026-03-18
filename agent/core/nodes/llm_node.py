from typing import Optional

from langchain_core.messages import SystemMessage
from langgraph.runtime import Runtime

from agent.core.llm_cache import get_llm
from agent.utils.runtime_context import (
    AgentRuntimeContext,
    get_active_tools_from_runtime,
    get_model_from_runtime,
    get_provider_from_runtime,
    get_system_prompt_override_from_runtime,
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
    all_tools_by_name = {t.name: t for t in tools}

    def llm_call(
        state: AgentState,
        runtime: Runtime[AgentRuntimeContext],
    ):
        """LLM decides whether to call a tool or not"""
        # 1. Filter tools based on active_tools from RuntimeContext
        active_tool_names = get_active_tools_from_runtime(runtime)
        if active_tool_names:
            filtered_tools = [all_tools_by_name[n] for n in active_tool_names if n in all_tools_by_name]
        else:
            filtered_tools = tools  # Empty list = all tools

        # 2. System prompt: override > parameter > template
        prompt_override = get_system_prompt_override_from_runtime(runtime)
        if prompt_override:
            system_message = prompt_override
        elif system_prompt is not None:
            system_message = system_prompt
        else:
            system_message = get_system_instruction(
                state["working_dir"], agent_type=agent_type
            )

        # Append dynamic context (current time)
        system_message += get_dynamic_context()

        # 3. Resolve LLM and bind filtered tools
        provider = get_provider_from_runtime(runtime)
        model = get_model_from_runtime(runtime)
        llm = get_llm(provider=provider, model=model)
        if filtered_tools:
            llm_with_tools = llm.bind_tools(filtered_tools)
        else:
            llm_with_tools = llm

        result = llm_with_tools.invoke(
            [SystemMessage(content=system_message)] + state["messages"]
        )

        return {"messages": [result]}

    return llm_call
