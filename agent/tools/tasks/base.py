from typing import Callable, Dict, List, Literal, Optional

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from agent.utils.runtime_context import resolve_working_dir
from agent.tools.tasks.loader import SubAgentConfig, load_all_sub_agents


class DelegateInput(BaseModel):
    """Input schema cho delegate tool."""

    task_name: str = Field(
        description=(
            "A short descriptive name for the task "
            "(e.g., 'research_ai_news', 'compare_products')"
        )
    )
    task_description: str = Field(
        description=(
            "Detailed description of what needs to be done. Be specific about: "
            "what information to find, which sources to check, "
            "what format the result should be in."
        )
    )
    subagent_name: Optional[str] = Field(
        default=None,
        description=(
            "The specific sub-agent to use for this task. "
            "Refer to the tool description for available options."
        )
    )
    toolkits: List[Literal["web", "file", "bash", "code", "gmail"]] = Field(
        default=["web"],
        description=(
            "List of toolkits available to the sub-agent. "
            "Options: 'web' (search & fetch), 'file' (read/write files), "
            "'bash' (run shell commands), 'code' (execute Python code), "
            "'gmail' (read emails - handles auth internally). "
            "Ignored if subagent_name is provided and has defined tools."
        ),
    )
    system_prompt: Optional[str] = Field(
        default=None,
        description=(
            "Optional custom system prompt for the sub-agent. "
            "If not provided, a default prompt is used. "
            "Ignored if subagent_name is provided."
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
        agent_factory: Optional[Callable] = None,
        graph_builder_factory: Optional[Callable] = None,
    ):
        """
        Args:
            provider: LLM provider (cùng với main agent)
            model: Tên model (cùng với main agent)
            root_dir: Thư mục gốc cho file/bash tools
            agent_factory: Dependency inject core.create_agent
            graph_builder_factory: Dependency inject core.get_graph_builder
        """
        self.provider = provider
        self.model = model
        self.root_dir = root_dir
        self.agent_factory = agent_factory
        self.graph_builder_factory = graph_builder_factory

        # Load sub-agents from default directory
        try:
            configs = load_all_sub_agents()
            self.subagents: Dict[str, SubAgentConfig] = {c.name.lower(): c for c in configs}
        except Exception as e:
            print(f"Warning: Failed to load sub-agents: {e}")
            self.subagents = {}

    def _resolve_tools(self, toolkits: List[str], root_dir: str) -> list:
        """Resolve toolkit names to list of tool instances."""
        resolved = []

        # Deduplicate toolkits
        toolkits = list(set(toolkits))

        for tk in toolkits:
            if tk == "web":
                from agent.tools.web_tools import WebToolkit

                resolved.extend(WebToolkit().get_tools())
            elif tk == "file":
                from agent.tools.file_ops import FileToolkit

                resolved.extend(FileToolkit(working_dir=root_dir).get_tools())
            elif tk == "bash":
                from agent.tools.bash_tools import BashToolkit

                resolved.extend(BashToolkit(working_dir=root_dir).get_tools())
            elif tk == "code":
                from agent.tools.code import CodeExecutionToolkit

                resolved.extend(CodeExecutionToolkit(working_dir=root_dir).get_tools())
            elif tk == "gmail":
                from agent.tools.gmail import GmailToolkit

                resolved.extend(GmailToolkit().get_tools())
            elif tk == "internet_search": # Mapping for old config style if needed, or alias
                 from agent.tools.web_tools import WebToolkit
                 resolved.extend(WebToolkit().get_tools())

        return resolved

    async def _delegate(
        self,
        task_name: str,
        task_description: str,
        subagent_name: Optional[str] = None,
        toolkits: List[str] = None,
        system_prompt: Optional[str] = None,
        config=None,
    ) -> str:
        """Execute task delegation to sub-agent."""

        toolkits = toolkits or ["web"]
        prompt = system_prompt or DEFAULT_SUB_AGENT_PROMPT

        # Ưu tiên runtime provider/model từ config (nếu có), fallback về instance values
        cfg = (config or {}).get("configurable", {}) if isinstance(config, dict) else {}
        runtime_provider = cfg.get("provider") or self.provider
        runtime_model = cfg.get("model") or self.model

        model_to_use = runtime_model
        resolved_root_dir = resolve_working_dir(config=config, fallback=self.root_dir)

        graph_builder = None
        recursion_limit = 50 # Default recursion limit

        # Override with sub-agent config if provided
        if subagent_name and subagent_name.lower() in self.subagents:
            agent_config = self.subagents[subagent_name.lower()]
            if agent_config.tools:
                toolkits = agent_config.tools
            if agent_config.system_prompt:
                prompt = agent_config.system_prompt
            if agent_config.model:
                model_to_use = agent_config.model
            if agent_config.graph:
                if self.graph_builder_factory:
                    graph_builder = self.graph_builder_factory(agent_config.graph)
                else:
                    raise RuntimeError("graph_builder_factory not provided to TaskToolkit")
            if agent_config.max_iter:
                recursion_limit = agent_config.max_iter

        tools = self._resolve_tools(toolkits, resolved_root_dir)

        if self.agent_factory:
            sub_agent = self.agent_factory(
                provider=runtime_provider,
                model=model_to_use,
                tools=tools,
                system_prompt=prompt,
                graph_builder=graph_builder,
            )
        else:
            raise RuntimeError("agent_factory not provided to TaskToolkit")

        try:
            result = await sub_agent.ainvoke(
                {
                    "messages": [{"role": "user", "content": task_description}],
                    "working_dir": resolved_root_dir,
                },
                config={
                    "configurable": {
                        "thread_id": f"delegate-{task_name}",
                        "working_dir": resolved_root_dir,
                        "provider": runtime_provider,
                        "model": model_to_use,
                    },
                    "recursion_limit": recursion_limit,
                },
                context={
                    "working_dir": resolved_root_dir,
                    "provider": runtime_provider,
                    "model": model_to_use,
                },
            )
            return result["messages"][-1].content
        except Exception as e:
            return f"Error executing sub-agent task '{task_name}': {str(e)}"

    def get_tools(self) -> list:
        """Return list of tools (delegate tool)."""

        subagent_descriptions = ""
        if self.subagents:
            subagent_descriptions = "\n\nAvailable Specialized Agents:\n"
            for name, config in self.subagents.items():
                subagent_descriptions += f"- '{name}': {config.description}\n"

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
                "You can specify a `subagent_name` to use a specialized agent configuration, "
                "or provide `toolkits` and `system_prompt` for a custom agent."
                f"{subagent_descriptions}\n"
                "**IMPORTANT**: For email tasks, ALWAYS use the 'gmail' toolkit. "
                "The sub-agent handles authentication (OAuth) internally, "
                "so you DO NOT need to ask the user for credentials."
            ),
            args_schema=DelegateInput,
        )
        return [delegate_tool]
