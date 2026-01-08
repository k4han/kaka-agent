from langchain_core.messages import SystemMessage

from agent.core.state import AgentState
from agent.instructions import get_system_instruction


def create_llm_call(llm_with_tools):
    """Tạo node LLM call với tools đã bind

    Args:
        llm_with_tools: LLM instance đã bind tools

    Returns:
        Function node cho LangGraph
    """
    def llm_call(state: AgentState):
        """LLM decides whether to call a tool or not"""
        active_skills = state.get("active_skills", [])
        system_message = get_system_instruction(state["working_dir"], active_skills)
        # print("System Instruction:", system_message)
        # print("="*50)
        result = llm_with_tools.invoke(
            [SystemMessage(content=system_message)] + state["messages"]
        )

        return {"messages": [result]}

    return llm_call
