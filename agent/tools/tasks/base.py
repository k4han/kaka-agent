from typing import List, Literal, Optional

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field


class DelegateInput(BaseModel):
    """Input schema cho delegate tool."""

    task_name: str = Field(
        description=(
            "A short descriptive name for the task "
            "(e.g., 'research AI news', 'compare products')"
        )
    )
    task_description: str = Field(
        description=(
            "Detailed description of what needs to be done. Be specific about: "
            "what information to find, which sources to check, "
            "what format the result should be in."
        )
    )
    toolkits: List[Literal["web", "file", "bash", "code", "gmail"]] = Field(
        default=["web"],
        description=(
            "List of toolkits available to the sub-agent. "
            "Options: 'web' (search & fetch), 'file' (read/write files), "
            "'bash' (run shell commands), 'code' (execute Python code), "
            "'bash' (run shell commands), 'code' (execute Python code), "
            "'gmail' (read emails - handles auth internally)"
        ),
    )
    system_prompt: Optional[str] = Field(
        default=None,
        description=(
            "Optional custom system prompt for the sub-agent. "
            "If not provided, a default prompt is used."
        ),
    )


DEFAULT_SUB_AGENT_PROMPT = (
    "You are an autonomous assistant that completes tasks independently. "
    "Use the tools available to you to accomplish the given task thoroughly. "
    "Return a clear, well-structured result. "
    "IMPORTANT: If you have access to the 'gmail' toolkit, use it immediately "
    "to access emails. Authentication is handled automatically by the system. "
    "Do NOT ask the user for credentials or login information. "
    "Just call the tools."
)


class TaskToolkit:
    """Toolkit cho việc ủy quyền task cho sub-agent.

    Tạo tool `delegate` sinh ra một LangGraph sub-agent sử dụng
    cùng LLM provider/model với main agent. Sub-agent chạy tự chủ
    và chỉ trả về kết quả cuối cùng.

    Usage:
        toolkit = TaskToolkit(provider="openrouter", model="grok-4.1-fast")
        tools = toolkit.get_tools()
    """

    def __init__(
        self,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        root_dir: str = ".",
    ):
        """
        Args:
            provider: LLM provider (cùng với main agent)
            model: Tên model (cùng với main agent)
            root_dir: Thư mục gốc cho file/bash tools
        """
        self.provider = provider
        self.model = model
        self.root_dir = root_dir

    def _resolve_tools(self, toolkits: List[str]) -> list:
        """Resolve tên toolkit thành danh sách tool instances."""
        resolved = []

        for tk in toolkits:
            if tk == "web":
                from agent.tools.web import WebToolkit

                resolved.extend(WebToolkit().get_tools())
            elif tk == "file":
                from agent.tools.file import FileToolkit

                resolved.extend(FileToolkit(working_dir=self.root_dir).get_tools())
            elif tk == "bash":
                from agent.tools.bash import BashToolkit

                resolved.extend(BashToolkit(working_dir=self.root_dir).get_tools())
            elif tk == "code":
                from agent.tools.code import CodeExecutionToolkit

                resolved.extend(CodeExecutionToolkit(working_dir=self.root_dir).get_tools())
            elif tk == "gmail":
                from agent.tools.gmail import GmailToolkit

                resolved.extend(GmailToolkit().get_tools())

        return resolved

    async def _delegate(
        self,
        task_name: str,
        task_description: str,
        toolkits: List[str] = None,
        system_prompt: Optional[str] = None,
    ) -> str:
        """Thực thi ủy quyền task cho sub-agent."""
        from agent.tools.tasks.sub_agent import create_sub_agent

        toolkits = toolkits or ["web"]
        tools = self._resolve_tools(toolkits)
        prompt = system_prompt or DEFAULT_SUB_AGENT_PROMPT

        sub_agent = create_sub_agent(
            provider=self.provider,
            model=self.model,
            tools=tools,
            system_prompt=prompt,
        )

        result = await sub_agent.ainvoke(
            {
                "messages": [{"role": "user", "content": task_description}],
                "working_dir": self.root_dir,
            },
            config={"configurable": {"thread_id": f"delegate-{task_name}"}},
        )

        return result["messages"][-1].content

    def get_tools(self) -> list:
        """Trả về danh sách tools (delegate tool)."""
        delegate_tool = StructuredTool.from_function(
            coroutine=self._delegate,
            name="delegate",
            description=(
                "Delegate a task to an autonomous sub-agent that completes it "
                "independently and returns only the final result. Use this when "
                "you need to:\n"
                "- Research multiple websites or gather information from various sources\n"
                "- Perform multi-step operations (search → fetch → analyze)\n"
                "- Handle complex tasks that require many tool calls\n"
                "- Execute autonomous workflows without step-by-step guidance\n\n"
                "You can choose which toolkits the sub-agent has access to: "
                "'web', 'file', 'bash', 'gmail'.\n\n"
                "**IMPORTANT**: For email tasks, ALWAYS use the 'gmail' toolkit. "
                "The sub-agent handles authentication (OAuth) internally, "
                "so you DO NOT need to ask the user for credentials."
            ),
            args_schema=DelegateInput,
        )
        return [delegate_tool]
