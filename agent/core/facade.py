"""Agent Facade — Boundary layer bọc Langchain và lộ ra các API sạch cho Outer Layers."""

import logging
from typing import AsyncGenerator, Callable, Dict, List, Optional, Any

from langchain_core.messages import HumanMessage, RemoveMessage, trim_messages
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from agent.config import settings
from agent.core.graph import create_agent, get_graph_builder
from agent.core.graph_types import GraphBuilder
from agent.instructions import AgentType
from agent.providers import create_llm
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

    def get_runnable_config(self, thread_id: str, **metadata) -> dict:
        """Đóng gói config cho Langchain"""
        return {
            "configurable": {"thread_id": thread_id, **metadata},
            "recursion_limit": settings.recursion_limit,
        }

    async def chat(self, message: str, thread_id: str, **metadata) -> str:
        """Gửi message tới LLM và nhận câu trả lời dạng text."""
        result = await self.agent.ainvoke(
            {
                "messages": [HumanMessage(content=message)],
                "working_dir": self.working_dir,
            },
            config=self.get_runnable_config(thread_id, **metadata),
        )
        return result["messages"][-1].content

    async def stream_chat(
        self, message: str, thread_id: str, **metadata
    ) -> AsyncGenerator[dict, None]:
        """Stream response. Yield state dictionary qua từng node."""
        async for event in self.agent.astream(
            {
                "messages": [HumanMessage(content=message)],
                "working_dir": self.working_dir,
            },
            config=self.get_runnable_config(thread_id, **metadata),
            stream_mode="values",
        ):
            yield event

    def chat_sync(self, message: str, thread_id: str, **metadata) -> str:
        """Sync ver của chat()."""
        result = self.agent.invoke(
            {
                "messages": [HumanMessage(content=message)],
                "working_dir": self.working_dir,
            },
            config=self.get_runnable_config(thread_id, **metadata),
        )
        return result["messages"][-1].content
        
    def stream_chat_sync(self, message: str, thread_id: str, **metadata):
        """Sync ver của stream_chat()."""
        for event in self.agent.stream(
            {
                "messages": [HumanMessage(content=message)],
                "working_dir": self.working_dir,
            },
            config=self.get_runnable_config(thread_id, **metadata),
            stream_mode="values",
        ):
            yield event

    async def clear_history(self, thread_id: str) -> bool:
        """Xóa toàn bộ memory của user thread này."""
        try:
            from agent.core.checkpointer import HybridSqliteSaver
            if isinstance(self.agent.checkpointer, HybridSqliteSaver):
                await self.agent.checkpointer.adelete_thread(thread_id)
                logger.info(f"Deleted checkpoint data for thread {thread_id}")
            else:
                config = self.get_runnable_config(thread_id)
                state = await self.agent.aget_state(config)
                if not state or not state.values or not state.values.get("messages"):
                    return True
                await self.agent.aupdate_state(
                    config,
                    {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES)]},
                    as_node="__start__",
                )
            return True
        except Exception as e:
            logger.error(f"Failed to clear history for thread {thread_id}: {e}", exc_info=True)
            return False

    async def trim_messages(self, thread_id: str, max_tokens: int = 48000, strategy: str = "last") -> int:
        """Giới hạn memory."""
        config = self.get_runnable_config(thread_id)
        try:
            state = await self.agent.aget_state(config)
            if not state or not state.values or "messages" not in state.values:
                return 0

            messages = state.values["messages"]
            if not messages:
                return 0

            trimmed = trim_messages(
                messages,
                max_tokens=max_tokens,
                token_counter="approximate",
                strategy=strategy,
                start_on="human",
                include_system=True,
            )

            if len(trimmed) >= len(messages):
                return 0

            trimmed_ids = {m.id for m in trimmed}
            removes = [
                RemoveMessage(id=m.id) for m in messages if m.id not in trimmed_ids
            ]

            if removes:
                await self.agent.aupdate_state(config, {"messages": removes})
                logger.info(f"Trimmed {len(removes)} messages for thread {thread_id}")

            return len(removes)
        except Exception as e:
            logger.warning(f"Failed to trim messages for thread {thread_id}: {e}")
            return 0
            
    def get_thread_history(self, thread_id: str) -> list:
        """Lấy danh sách messages."""
        try:
            state = self.agent.get_state(self.get_runnable_config(thread_id))
            return state.values.get("messages", [])
        except Exception:
            return []
