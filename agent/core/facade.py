"""Agent Facade — Boundary layer bọc Langchain và lộ ra các API sạch cho Outer Layers."""

import logging
from typing import Any, AsyncGenerator, List, Optional

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from agent.config import settings
from agent.core.graph import create_agent, get_graph_builder
from agent.core.graph_types import GraphBuilder
from agent.core.runtime_context import AgentRuntimeContext
from agent.instructions import AgentType
from agent.providers import create_llm
from agent.services.memory_service import MemoryService
from agent.tools.loader import get_default_tools

logger = logging.getLogger(__name__)


class AgentFacade:
    """Facade đứng chắn giữa Agent Core (Langgraph) và Outer Layers (Bots, Scheduler).
    Outer layers không cần import `HumanMessage`, `RemoveMessage` hay biết về cấu trúc State.
    """

    def __init__(
        self,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        working_dir: str = ".",
        agent_type: AgentType = AgentType.CODING,
    ):
        self.provider = provider
        self.model = model
        self.working_dir = working_dir
        self.agent_type = agent_type

        # Init LLM
        self.llm = create_llm(provider=provider, model=model)

        # Init Tools
        self.tools = get_default_tools(
            working_dir,
            provider=provider,
            model=model,
            agent_factory=self._agent_factory_for_tasks,
            graph_builder_factory=get_graph_builder,
        )

        # Build Agent
        self.agent = create_agent(
            llm=self.llm,
            tools=self.tools,
            agent_type=self.agent_type,
        )

        # Memory management (delegated to MemoryService)
        self.memory = MemoryService(agent=self.agent)

    def _agent_factory_for_tasks(
        self,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        tools: Optional[List] = None,
        system_prompt: Optional[str] = None,
        graph_builder: Optional[GraphBuilder] = None,
    ) -> Any:
        """Dùng cho TaskToolkit (sub-agents)"""
        llm = create_llm(provider=provider, model=model)
        return create_agent(
            llm=llm,
            tools=tools or [],
            system_prompt=system_prompt,
            graph_builder=graph_builder,
        )

    def get_runnable_config(
        self,
        thread_id: str,
        working_dir: Optional[str] = None,
        **metadata,
    ) -> dict:
        """Đóng gói config cho Langchain."""
        resolved_working_dir = working_dir or self.working_dir
        return {
            "configurable": {
                "thread_id": thread_id,
                "working_dir": resolved_working_dir,
                **metadata,
            },
            "recursion_limit": settings.recursion_limit,
        }

    def get_runtime_context(
        self,
        working_dir: Optional[str] = None,
    ) -> AgentRuntimeContext:
        """Build runtime context passed to LangGraph nodes."""
        resolved_working_dir = working_dir or self.working_dir
        return {"working_dir": resolved_working_dir}

    # ── Chat / Stream ────────────────────────────────────────

    async def chat(
        self,
        message: str,
        thread_id: str,
        cwd: Optional[str] = None,
        **metadata,
    ) -> str:
        """Gửi message tới LLM và nhận câu trả lời dạng text."""
        resolved_cwd = cwd or self.working_dir
        result = await self.agent.ainvoke(
            {
                "messages": [HumanMessage(content=message)],
                "working_dir": resolved_cwd,
            },
            config=self.get_runnable_config(
                thread_id,
                working_dir=resolved_cwd,
                **metadata,
            ),
            context=self.get_runtime_context(resolved_cwd),
        )
        return result["messages"][-1].content

    async def stream_chat(
        self,
        message: str,
        thread_id: str,
        cwd: Optional[str] = None,
        **metadata,
    ) -> AsyncGenerator[dict, None]:
        """Stream response. Yield state dictionary qua từng node."""
        resolved_cwd = cwd or self.working_dir
        async for event in self.agent.astream(
            {
                "messages": [HumanMessage(content=message)],
                "working_dir": resolved_cwd,
            },
            config=self.get_runnable_config(
                thread_id,
                working_dir=resolved_cwd,
                **metadata,
            ),
            context=self.get_runtime_context(resolved_cwd),
            stream_mode="values",
        ):
            yield event

    async def stream_chat_acp(
        self,
        message: str,
        thread_id: str,
        cwd: Optional[str] = None,
        **metadata,
    ) -> AsyncGenerator[dict, None]:
        """Stream response for ACP with both graph state and token chunks."""
        resolved_cwd = cwd or self.working_dir
        async for mode, event in self.agent.astream(
            {
                "messages": [HumanMessage(content=message)],
                "working_dir": resolved_cwd,
            },
            config=self.get_runnable_config(
                thread_id,
                working_dir=resolved_cwd,
                **metadata,
            ),
            context=self.get_runtime_context(resolved_cwd),
            stream_mode=["values", "messages"],
        ):
            yield {"mode": mode, "data": event}

    def chat_sync(
        self,
        message: str,
        thread_id: str,
        cwd: Optional[str] = None,
        **metadata,
    ) -> str:
        """Sync ver của chat()."""
        resolved_cwd = cwd or self.working_dir
        result = self.agent.invoke(
            {
                "messages": [HumanMessage(content=message)],
                "working_dir": resolved_cwd,
            },
            config=self.get_runnable_config(
                thread_id,
                working_dir=resolved_cwd,
                **metadata,
            ),
            context=self.get_runtime_context(resolved_cwd),
        )
        return result["messages"][-1].content

    def stream_chat_sync(
        self,
        message: str,
        thread_id: str,
        cwd: Optional[str] = None,
        **metadata,
    ):
        """Sync ver của stream_chat()."""
        resolved_cwd = cwd or self.working_dir
        for event in self.agent.stream(
            {
                "messages": [HumanMessage(content=message)],
                "working_dir": resolved_cwd,
            },
            config=self.get_runnable_config(
                thread_id,
                working_dir=resolved_cwd,
                **metadata,
            ),
            context=self.get_runtime_context(resolved_cwd),
            stream_mode="values",
        ):
            yield event

    # ── Memory (delegated to MemoryService) ──────────────────

    async def clear_history(self, thread_id: str) -> bool:
        """Xóa toàn bộ memory — delegates to MemoryService."""
        return await self.memory.clear_history(thread_id)

    async def trim_messages(self, thread_id: str, max_tokens: int = 48000, strategy: str = "last") -> int:
        """Giới hạn memory — delegates to MemoryService."""
        return await self.memory.trim_messages(thread_id, max_tokens, strategy)

    def get_thread_history(self, thread_id: str) -> list:
        """Lấy danh sách messages — delegates to MemoryService."""
        return self.memory.get_thread_history(thread_id)

    # ── Stream Event Classification ──────────────────────────

    @staticmethod
    def classify_stream_event(last_msg) -> tuple[str, list[str]]:
        """Phân loại message cuối cùng trong stream event.

        Returns:
            Tuple (event_type, tool_names):
            - ("tool_call", ["web_search", ...]) — LLM muốn gọi tools
            - ("tool_result", ["web_search", ...]) — Tool đã trả kết quả
            - ("final", []) — Final answer
            - ("other", []) — HumanMessage hoặc unknown
        """
        if isinstance(last_msg, AIMessage):
            if last_msg.tool_calls:
                tool_names = [tc["name"] for tc in last_msg.tool_calls]
                return ("tool_call", tool_names)
            else:
                return ("final", [])
        elif isinstance(last_msg, ToolMessage):
            return ("tool_result", [last_msg.name] if hasattr(last_msg, 'name') and last_msg.name else [])
        return ("other", [])

    # ── Scheduled Task Execution ─────────────────────────────

    async def run_task_isolated(self, task: str, thread_id: str, **metadata) -> str:
        """Chạy một task độc lập (ví dụ: từ scheduler) và trả về text response.

        Args:
            task: Câu lệnh/prompt của task.
            thread_id: ID của thread để chạy task (thường dùng thread_id riêng để isolate history).
            **metadata: Additional metadata truyền vào config.
        """
        logger.info("Running isolated task for thread %s", thread_id)
        return await self.chat(task, thread_id=thread_id, **metadata)

    async def inject_exchange(
        self,
        human_content: str,
        ai_content: str,
        thread_id: str,
        **metadata
    ) -> None:
        """Inject cặp HumanMessage và AIMessage trực tiếp vào checkpointer.

        Dùng để đẩy record tác vụ background (scheduler) vào thread chính của user
        để user thấy context trong lịch sử chat.
        """
        try:
            logger.info("Injecting background exchange into thread %s", thread_id)
            config = self.get_runnable_config(thread_id, **metadata)
            await self.agent.aupdate_state(
                config=config,
                values={
                    "messages": [
                        HumanMessage(content=human_content),
                        AIMessage(content=ai_content),
                    ]
                },
            )
        except Exception as e:
            logger.error("Failed to inject exchange into thread %s: %s", thread_id, e, exc_info=True)
            raise
