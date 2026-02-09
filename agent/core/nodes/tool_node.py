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
        for tool_call in state["messages"][-1].tool_calls:
            tool_name = tool_call["name"]
            tool = tools_by_name.get(tool_name)

            if tool is None:
                available = ", ".join(sorted(tools_by_name.keys()))
                observation = (
                    f"Error: Tool '{tool_name}' does not exist. "
                    f"Available tools: [{available}]. "
                    f"Please use one of the available tools or handle the task differently."
                )
            else:
                try:
                    observation = tool.invoke(tool_call["args"])
                except Exception as e:
                    observation = f"Error executing tool '{tool_name}': {e}"

            result.append(
                ToolMessage(content=observation, tool_call_id=tool_call["id"])
            )
        return {"messages": result}

    return tool_node


def should_continue(state: AgentState) -> Literal["tool_node", "__end__"]:
    """Decide if we should continue the loop or stop based upon whether the LLM made a tool call"""
    messages = state["messages"]
    last_message = messages[-1]

    if last_message.tool_calls:
        return "tool_node"

    return END
