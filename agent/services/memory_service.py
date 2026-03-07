"""Memory Service — Quản lý conversation history và memory trimming.

Tách từ AgentFacade để giảm responsibilities (SRP).
Xử lý: clear_history, trim_messages, get_thread_history.
"""

import logging

from langchain_core.messages import RemoveMessage, trim_messages
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from agent.config import settings

logger = logging.getLogger(__name__)


class MemoryService:
    """Quản lý conversation memory cho agent.

    Cần inject compiled agent (có checkpointer) để thao tác trên memory.
    """

    def __init__(self, agent=None):
        """Initialize MemoryService.

        Args:
            agent: Compiled LangGraph agent with checkpointer
        """
        self._agent = agent

    def set_agent(self, agent) -> None:
        """Late-bind agent (useful when agent is created after service)."""
        self._agent = agent

    def _get_config(self, thread_id: str, **metadata) -> dict:
        """Tạo runnable config cho LangGraph."""
        return {
            "configurable": {"thread_id": thread_id, **metadata},
            "recursion_limit": settings.recursion_limit,
        }

    async def clear_history(self, thread_id: str) -> bool:
        """Xóa toàn bộ memory của user thread này."""
        if not self._agent:
            logger.warning("No agent set for MemoryService")
            return False

        try:
            # Dùng duck typing để kiểm tra checkpointer có hỗ trợ adelete_thread hay không
            # thay vì import trực tiếp HybridSqliteSaver (tránh vi phạm architecture layer)
            if hasattr(self._agent.checkpointer, "adelete_thread"):
                await self._agent.checkpointer.adelete_thread(thread_id)
                logger.info(f"Deleted checkpoint data for thread {thread_id}")
            else:
                config = self._get_config(thread_id)
                state = await self._agent.aget_state(config)
                if not state or not state.values or not state.values.get("messages"):
                    return True
                await self._agent.aupdate_state(
                    config,
                    {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES)]},
                    as_node="__start__",
                )
            return True
        except Exception as e:
            logger.error(f"Failed to clear history for thread {thread_id}: {e}", exc_info=True)
            return False

    async def trim_messages(
        self, thread_id: str, max_tokens: int = 48000, strategy: str = "last"
    ) -> int:
        """Giới hạn memory bằng cách trim messages cũ."""
        if not self._agent:
            return 0

        config = self._get_config(thread_id)
        try:
            state = await self._agent.aget_state(config)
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
                await self._agent.aupdate_state(config, {"messages": removes})
                logger.info(f"Trimmed {len(removes)} messages for thread {thread_id}")

            return len(removes)
        except Exception as e:
            logger.warning(f"Failed to trim messages for thread {thread_id}: {e}")
            return 0

    def get_thread_history(self, thread_id: str) -> list:
        """Lấy danh sách messages trong thread."""
        if not self._agent:
            return []
        try:
            state = self._agent.get_state(self._get_config(thread_id))
            return state.values.get("messages", [])
        except Exception:
            return []
