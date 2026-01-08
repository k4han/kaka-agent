from typing import Literal

from langchain_core.messages import ToolMessage
from langgraph.graph import END

from agent.core.state import AgentState


def create_tool_node(tools_by_name: dict):
    """Tạo tool node với danh sách tools

    Args:
        tools_by_name: Dict mapping tool name -> tool instance

    Returns:
        Function node cho LangGraph
    """
    def tool_node(state: AgentState):
        """Performs the tool call"""
        result = []
        active_skills = state.get("active_skills", [])
        if active_skills is None:
            active_skills = []
        active_skills = list(active_skills)

        for tool_call in state["messages"][-1].tool_calls:
            tool = tools_by_name[tool_call["name"]]
            observation = tool.invoke(tool_call["args"])
            result.append(
                ToolMessage(content=observation, tool_call_id=tool_call["id"])
            )

            # Update active_skills
            if tool_call["name"] == "load_skill":
                skill_name = tool_call["args"].get("skill_name")
                if skill_name and skill_name not in active_skills:
                    active_skills.append(skill_name)
            elif tool_call["name"] == "unload_skill":
                skill_name = tool_call["args"].get("skill_name")
                if skill_name and skill_name in active_skills:
                    active_skills.remove(skill_name)

        return {"messages": result, "active_skills": active_skills}

    return tool_node


def should_continue(state: AgentState) -> Literal["tool_node", "__end__"]:
    """Decide if we should continue the loop or stop based upon whether the LLM made a tool call"""
    messages = state["messages"]
    last_message = messages[-1]

    if last_message.tool_calls:
        return "tool_node"

    return END
