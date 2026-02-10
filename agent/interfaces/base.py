"""Base interface class"""

from abc import ABC, abstractmethod
from typing import Any, Generator, Optional
from uuid import uuid4

from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig

from agent.config import settings
from agent.core import create_agent
from agent.instructions import AgentType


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
        self.provider = provider or settings.default_provider
        self.model = model
        self.working_dir = working_dir
        self.recursion_limit = recursion_limit or settings.recursion_limit
        self.thread_id = thread_id or str(uuid4())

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
