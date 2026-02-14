"""Base interface class"""

import logging
from abc import ABC, abstractmethod
from typing import Any, Generator, Optional
from uuid import uuid4

from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig

from agent.config import settings
from agent.core import create_agent
from agent.instructions import AgentType

logger = logging.getLogger(__name__)


class BaseInterface(ABC):
    """Base class for all agent interfaces"""

    def __init__(
        self,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        working_dir: str = ".",
        recursion_limit: int = None,
        agent_type: AgentType = AgentType.CODING,
        thread_id: Optional[str] = None,
    ):
        from agent.services.config_store import get_config_store

        config_store = get_config_store()
        # Đọc provider từ ConfigStore nếu không được truyền vào
        # ConfigStore lưu config từ dashboard, cho phép dynamic update
        # Model sẽ được resolve trong factory.create_llm() dựa trên provider
        resolved_provider = provider or config_store.get("agent.default_provider") or settings.default_provider

        self.provider = resolved_provider
        self.model = model  # Model sẽ được set tự động bởi LLM factory
        self.working_dir = working_dir
        self.recursion_limit = recursion_limit or settings.recursion_limit
        self.thread_id = thread_id or str(uuid4())
        self._config_store = config_store

        # Create agent
        self.agent = create_agent(
            provider=self.provider,
            model=self.model,
            root_dir=self.working_dir,
            agent_type=agent_type,
        )

    def get_config(self) -> RunnableConfig:
        """Get runnable config"""
        return {
            "configurable": {"thread_id": self.thread_id},
            "recursion_limit": self.recursion_limit,
        }

    def new_thread(self) -> str:
        """Tạo thread mới — bắt đầu conversation mới, history cũ vẫn giữ trong DB."""
        self.thread_id = str(uuid4())
        return self.thread_id

    def set_thread(self, thread_id: str) -> None:
        """Chuyển sang thread có sẵn — tiếp tục conversation cũ."""
        self.thread_id = thread_id

    def reload_config(self) -> None:
        """Reload provider từ ConfigStore - gọi khi config thay đổi.
        
        Model sẽ được resolve tự động bởi LLM factory dựa trên provider.
        Agent cũ vẫn dùng LLM cũ. Để áp dụng provider mới,
        cần khởi động lại bot.
        """
        provider = self._config_store.get("agent.default_provider") or settings.default_provider

        if provider != self.provider:
            self.provider = provider
            self.model = None
            logger.info(f"Config reloaded: provider={provider}, model=auto")

    def get_thread_history(self) -> list:
        """Lấy message history từ checkpointer cho thread hiện tại."""
        try:
            state = self.agent.get_state(self.get_config())
            return state.values.get("messages", [])
        except Exception:
            return []

    def stream(self, message: str) -> Generator[Any, None, None]:
        """Stream response for a message"""
        for event in self.agent.stream(
            {
                "messages": [HumanMessage(content=message)],
                "working_dir": self.working_dir,
            },
            config=self.get_config(),
            stream_mode="values",
        ):
            yield event

    def invoke(self, message: str) -> Any:
        """Invoke agent with a message"""
        return self.agent.invoke(
            {
                "messages": [HumanMessage(content=message)],
                "working_dir": self.working_dir,
            },
            config=self.get_config(),
        )

    @abstractmethod
    def run(self):
        """Run the interface"""
        pass
