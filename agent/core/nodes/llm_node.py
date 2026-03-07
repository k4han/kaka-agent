from typing import Optional

from langchain_core.messages import SystemMessage

from agent.core.state import AgentState
from agent.instructions import AgentType, get_system_instruction
from agent.instructions.environment import get_dynamic_context


def create_llm_call(
    llm_with_tools,
    system_prompt: Optional[str] = None,
    agent_type: AgentType = AgentType.CODING,
):
    """Create LLM call node with bound tools

    Args:
        llm_with_tools: LLM instance with bound tools
        system_prompt: Custom system prompt. If None, uses default system instruction.
        agent_type: Agent type — used when system_prompt is None to select template.

    Returns:
        Function node cho LangGraph
    """
    def llm_call(state: AgentState):
        """LLM decides whether to call a tool or not"""
        if system_prompt is not None:
            system_message = system_prompt
        else:
            system_message = get_system_instruction(
                state["working_dir"], agent_type=agent_type
            )

        # Append dynamic context (current time)
        system_message += get_dynamic_context()

        result = llm_with_tools.invoke(
            [SystemMessage(content=system_message)] + state["messages"]
        )

        return {"messages": [result]}

    return llm_call
