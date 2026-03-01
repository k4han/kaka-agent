"""Base Messenger Bot - Abstract base class for all messenger bots"""

import logging
from abc import ABC, abstractmethod
from typing import AsyncGenerator, Optional

from agent.config import settings
from agent.core.facade import AgentFacade
from agent.interfaces.base import BaseInterface

logger = logging.getLogger(__name__)


class BaseMessengerBot(BaseInterface):
    """Abstract base class for messenger bot implementations.
    
    Provides common functionality for all messenger bots:
    - Agent creation and management
    - Message processing
    - Session isolation per user
    
    Subclasses must implement:
    - start(): Start the bot
    - stop(): Stop the bot
    - _send_message(): Send message to user
    """

    def __init__(
        self,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        working_dir: str = ".",
        recursion_limit: Optional[int] = None,
        config_store=None,
        bot_manager=None,
    ):
        """Initialize BaseMessengerBot.
        
        Args:
            provider: LLM provider
            model: Model name
            working_dir: Working directory for file operations
            recursion_limit: Max recursion for agent
            config_store: Injected ConfigStore instance
            bot_manager: Injected BotManager instance
        """
        self._config_store = config_store

        # Nếu model chưa có, lấy default model từ config store hoặc settings
        if not model:
            if config_store:
                model = config_store.get("agent.default_model") or settings.default_model
            else:
                model = settings.default_model

        # Provider có thể None tại đây, create_llm sẽ tự extract từ model
        resolved_provider = provider

        self.provider = resolved_provider
        self.model = model
        self.working_dir = working_dir
        self.recursion_limit = recursion_limit or settings.recursion_limit

        # Create shared agent via Facade
        self.facade = AgentFacade(
            provider=self.provider,
            model=self.model,
            working_dir=self.working_dir,
        )

        # Bot manager reference
        self._bot_manager = bot_manager

        # Bot name for identification
        self._bot_name: str = "base"
        self._running: bool = False

    @property
    def is_running(self) -> bool:
        """Kiểm tra bot có đang chạy không."""
        return self._running


    def _get_config(self, thread_id: str, **metadata) -> dict:
        """Get runnable config for a specific thread.

        Args:
            thread_id: Unique identifier for the conversation
            **metadata: Extra metadata (user_id, interface_type, chat_id)
                        được truyền vào configurable để tools có thể access

        Returns:
            Config dictionary
        """
        return {
            "configurable": {"thread_id": thread_id, **metadata},
            "recursion_limit": self.recursion_limit,
        }

    async def process_message(
        self, message: str, user_id: str, **metadata
    ) -> str:
        """Process a message from a user.

        Args:
            message: User's message
            user_id: Unique user identifier (used as thread_id)
            **metadata: Extra metadata (interface_type, chat_id) cho tools

        Returns:
            Agent's response
        """
        try:
            response = await self.facade.chat(message, thread_id=user_id, **metadata)

            # Increment message count
            if self._bot_manager:
                self._bot_manager.increment_message_count(self._bot_name)

            return response

        except Exception as e:
            return f"❌ Error: {str(e)}"

    async def astream_message(
        self, message: str, user_id: str, **metadata
    ) -> AsyncGenerator[dict, None]:
        """Stream response node-by-node từ agent."""
        async for event in self.facade.stream_chat(message, thread_id=user_id, **metadata):
            yield event

        # Increment message count sau khi stream xong
        if self._bot_manager:
            self._bot_manager.increment_message_count(self._bot_name)

    @staticmethod
    def classify_stream_event(last_msg) -> tuple[str, list[str]]:
        """Phân loại message cuối cùng trong stream event.

        Delegates to AgentFacade to keep LangChain types in core layer.
        """
        return AgentFacade.classify_stream_event(last_msg)

    async def clear_history(self, user_id: str) -> bool:
        """Xóa toàn bộ history của user — delegate via Facade."""
        return await self.facade.clear_history(user_id)

    async def trim_thread_messages(
        self,
        user_id: str,
        max_tokens: int = 48000,
        strategy: str = "last",
    ) -> int:
        """Trim messages — delegate via Facade."""
        return await self.facade.trim_messages(user_id, max_tokens, strategy)

    @abstractmethod
    async def start(self) -> None:
        """Start the bot. Must be implemented by subclasses."""
        pass

    @abstractmethod
    async def stop(self) -> None:
        """Stop the bot. Must be implemented by subclasses."""
        pass

    @abstractmethod
    async def _send_message(self, user_id: str, message: str) -> None:
        """Send a message to a user. Must be implemented by subclasses.

        Args:
            user_id: User identifier
            message: Message to send
        """
        pass

    async def send_notification(self, chat_id: str, message: str) -> None:
        """Gửi notification tới user (dùng bởi SchedulerService).

        Override ở subclass để dùng rich formatting (Markdown→HTML, split, etc.).
        Mặc định fallback về _send_message.

        Args:
            chat_id: Chat/user ID
            message: Message to send
        """
        await self._send_message(chat_id, message)



    def _register_scheduler_notifier(self) -> None:
        """Register bot với SchedulerService làm notification callback.

        Gọi trong start() của subclass sau khi bot đã sẵn sàng gửi tin nhắn.
        """
        try:
            from agent.services.scheduler import get_scheduler

            scheduler = get_scheduler()
            if scheduler.is_started:
                scheduler.register_notifier(self._bot_name, self)
        except Exception as e:
            logger.warning("Could not register scheduler notifier: %s", e)
