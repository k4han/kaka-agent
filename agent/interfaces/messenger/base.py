"""Base Messenger Bot - Abstract base class for all messenger bots"""

import logging
from abc import ABC, abstractmethod
from typing import AsyncGenerator, Optional

from langchain_core.messages import AIMessage, ToolMessage

from agent.config import settings
from agent.core.facade import AgentFacade
from agent.services.bot_manager import get_bot_manager

logger = logging.getLogger(__name__)


class BaseMessengerBot(ABC):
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
    ):
        """Initialize BaseMessengerBot.
        
        Args:
            provider: LLM provider
            model: Model name
            working_dir: Working directory for file operations
            recursion_limit: Max recursion for agent
        """
        from agent.services.config_store import get_config_store

        config_store = get_config_store()
        # Đọc provider từ ConfigStore nếu không được truyền vào
        # ConfigStore lưu config từ dashboard, cho phép dynamic update
        # Model sẽ được resolve trong factory.create_llm() dựa trên provider
        # Note: default_provider đã deprecated, ta ưu tiên resolve từ model string

        # Nếu model chưa có, lấy default model từ config store
        if not model:
            model = config_store.get("agent.default_model") or settings.default_model

        # Provider có thể None tại đây, create_llm sẽ tự extract từ model
        resolved_provider = provider

        self.provider = resolved_provider
        self.model = model  # Model sẽ được set tự động bởi LLM factory
        self.working_dir = working_dir
        self.recursion_limit = recursion_limit or settings.recursion_limit
        self._config_store = config_store

        # Create shared agent via Facade
        self.facade = AgentFacade(
            provider=self.provider,
            model=self.model,
            working_dir=self.working_dir,
        )

        # Bot manager reference
        self._bot_manager = get_bot_manager()

        # Bot name for identification
        self._bot_name: str = "base"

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
        self._bot_manager.increment_message_count(self._bot_name)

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

    async def check_pairing(self, user_id: str, platform: str) -> bool:
        """Kiểm tra user có được phép tương tác không (đã pair với dashboard).

        Args:
            user_id: ID user trên nền tảng
            platform: Tên nền tảng ("telegram", "discord")

        Returns:
            True nếu đã pair, False nếu chưa
        """
        try:
            from agent.services.pairing import get_pairing_service

            pairing = get_pairing_service()
            return pairing.is_paired(platform, user_id)
        except Exception as e:
            logger.error("Failed to check pairing status: %s", e)
            return False

    async def handle_pair_command(
        self, code: str, platform: str, user_id: str, username: str
    ) -> bool:
        """Xử lý lệnh /pair.

        Args:
            code: Mã pair 6 số
            platform: Tên nền tảng
            user_id: ID user
            username: Username hiển thị

        Returns:
            True nếu pair thành công
        """
        try:
            from agent.services.pairing import get_pairing_service

            pairing = get_pairing_service()
            success = pairing.verify_code(code, platform, user_id, username)

            if success:
                await self.publish_audit_event(
                    "user_paired",
                    platform=platform,
                    chat_id=user_id,
                    username=username,
                )
            return success
        except Exception as e:
            logger.error("Failed to handle pair command: %s", e)
            return False

    async def publish_audit_event(
        self, action: str, **data
    ) -> None:
        """Publish audit event tới EventBus.

        Args:
            action: Tên hành động (e.g. "user_paired")
            **data: Dữ liệu kèm theo
        """
        try:
            from agent.services.event_bus import Event, get_event_bus

            event_bus = get_event_bus()
            await event_bus.publish(
                Event(
                    type="audit", data={"action": action, **data}
                )
            )
        except Exception as e:
            logger.warning("Failed to publish audit event: %s", e)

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
