import json
from typing import Literal

from langchain_core.messages import ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END
from langgraph.runtime import Runtime

from agent.core.state import AgentState
from agent.utils.runtime_context import (
    AgentRuntimeContext,
    reset_current_working_dir,
    resolve_working_dir,
    set_current_working_dir,
)


def create_tool_node(tools_by_name: dict):
    """Tạo async tool node với danh sách tools.

    Tool node nhận cả state và config từ LangGraph,
    truyền config xuống tool.ainvoke() để tools có thể
    access metadata (user_id, interface_type, chat_id, ...).

    Args:
        tools_by_name: Dict mapping tool name -> tool instance

    Returns:
        Async function node cho LangGraph
    """

    async def tool_node(
        state: AgentState,
        config: RunnableConfig,
        runtime: Runtime[AgentRuntimeContext],
    ):
        """Performs the tool call — async, passes config to tools."""
        # Propagate runtime working_dir from state into configurable metadata.
        config_payload = dict(config or {})
        configurable = dict(config_payload.get("configurable") or {})
        runtime_working_dir = resolve_working_dir(
            runtime=runtime,
            state=state,
            config=config,
        )
        if runtime_working_dir:
            configurable["working_dir"] = runtime_working_dir
        config_payload["configurable"] = configurable

        wd_token = set_current_working_dir(runtime_working_dir)

        result = []
        try:
            for tool_call in state["messages"][-1].tool_calls:
                try:
                    tool_name = tool_call["name"]
                    tool_id = tool_call.get("id")

                    # Check for missing ID (should not happen with compliant LLMs)
                    if not tool_id:
                         tool_id = "unknown_id"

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
                            observation = await tool.ainvoke(
                                tool_call["args"], config=config_payload
                            )
                        except Exception as e:
                            observation = f"Error executing tool '{tool_name}': {e}"

                    # Ensure content is a stable string payload for ToolMessage.
                    if isinstance(observation, (dict, list)):
                        try:
                            observation = json.dumps(observation, ensure_ascii=False)
                        except Exception:
                            observation = str(observation)
                    elif not isinstance(observation, str):
                        try:
                            observation = str(observation)
                        except Exception:
                            observation = "Error: Output could not be converted to string."

                    result.append(
                        ToolMessage(content=observation, tool_call_id=tool_id)
                    )
                except Exception as e:
                    # Critical fallback ensures we always return a message for every call
                    # to prevent "Not the same number of function calls and responses" error
                    tid = tool_call.get("id", "error_fallback_id") if isinstance(tool_call, dict) else "error_fallback_id"
                    result.append(
                        ToolMessage(content=f"Critical system error processing tool: {e}", tool_call_id=tid)
                    )
        finally:
            reset_current_working_dir(wd_token)
        return {"messages": result}

    return tool_node


def should_continue(state: AgentState) -> Literal["tool_node", "__end__"]:
    """Decide if we should continue the loop or stop based upon whether the LLM made a tool call."""
    messages = state["messages"]
    if not messages:
        return END

    last_message = messages[-1]
    if last_message.tool_calls:
        return "tool_node"

    return END
