"""Base Messenger Bot - Abstract base class for all messenger bots"""

import logging
from abc import abstractmethod
from typing import AsyncGenerator, Optional

from agent.config import settings
from agent.core.facade import AgentFacade
from agent.core.runtime_context import InterfaceProfile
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
        bot_name: str,
        token: Optional[str] = None,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        working_dir: str = ".",
        recursion_limit: Optional[int] = None,
        config_store=None,
        secret_store=None,
        facade: Optional[AgentFacade] = None,
        interface_profile: Optional[dict] = None,
    ):
        """Initialize BaseMessengerBot.

        Args:
            bot_name: Bot identifier name (telegram, discord)
            token: Bot token, if None will auto-detect from SecretStore or ConfigStore
            provider: LLM provider
            model: Model name
            working_dir: Working directory for file operations
            recursion_limit: Max recursion for agent
            config_store: Injected ConfigStore instance
            secret_store: Injected SecretStore instance
        """
        self._bot_name = bot_name
        self._config_store = config_store

        # Priority: Param > SecretStore > ConfigStore
        self.token = token
        if not self.token and secret_store:
            self.token = secret_store.get(f"bots.{self._bot_name}.token", "")
        if not self.token and config_store:
            self.token = config_store.get(f"bots.{self._bot_name}.token", "")

        if not self.token:
            raise ValueError(
                f"{self._bot_name.capitalize()} bot token is required. "
                "Set it via config, secret store, or pass as parameter."
            )

        # If model not set, get default model from config store or settings
        if not model:
            if config_store:
                model = config_store.get("agent.default_model") or settings.default_model
            else:
                model = settings.default_model

        # Provider can be None here, create_llm will extract from model
        resolved_provider = provider

        self.provider = resolved_provider
        self.model = model
        self.working_dir = working_dir
        self.recursion_limit = recursion_limit or settings.recursion_limit

        # Create shared agent via Facade
        self.facade = facade or AgentFacade(
            provider=self.provider,
            model=self.model,
            working_dir=self.working_dir,
        )

        self.interface_profile = interface_profile
        self._running: bool = False

    @property
    def is_running(self) -> bool:
        """Check if bot is running."""
        return self._running


    def _get_config(self, thread_id: str, **metadata) -> dict:
        """Get runnable config for a specific thread.

        Args:
            thread_id: Unique identifier for the conversation
            **metadata: Extra metadata (user_id, interface_type, chat_id)
                        passed to configurable so tools can access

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
            response = await self.facade.chat(
                message,
                thread_id=user_id,
                provider=self.provider,
                model=self.model,
                interface_profile=self.interface_profile,
                **metadata,
            )

            # Publish event to increment message count
            try:
                from agent.services.event_bus import Event, EventBus
                from agent.services.provider import services
                event_bus = services.get(EventBus)
                if event_bus:
                    # Non-blocking publish with asyncio.create_task if needed, or await directly?
                    # Since process_message is async, we can await
                    await event_bus.publish(
                        Event(type="bot_message_processed", data={"bot_name": self._bot_name})
                    )
            except Exception as ev_err:
                logger.warning(f"Failed to publish message processed event: {ev_err}")

            return response

        except Exception as e:
            return f"❌ Error: {str(e)}"

    async def astream_message(
        self, message: str, user_id: str, **metadata
    ) -> AsyncGenerator[dict, None]:
        """Stream response node-by-node from agent."""
        async for event in self.facade.stream_chat(
            message,
            thread_id=user_id,
            provider=self.provider,
            model=self.model,
            interface_profile=self.interface_profile,
            **metadata,
        ):
            yield event

        # Publish event to increment message count sau khi stream xong
        try:
            from agent.services.event_bus import Event, EventBus
            from agent.services.provider import services
            event_bus = services.get(EventBus)
            if event_bus:
                await event_bus.publish(
                    Event(type="bot_message_processed", data={"bot_name": self._bot_name})
                )
        except Exception as ev_err:
            logger.warning(f"Failed to publish message processed event: {ev_err}")

    @staticmethod
    def classify_stream_event(last_msg) -> tuple[str, list[str]]:
        """Phân loại message cuối cùng trong stream event.

        Delegates to AgentFacade to keep LangChain types in core layer.
        """
        return AgentFacade.classify_stream_event(last_msg)

    async def clear_history(self, user_id: str) -> bool:
        """Clear all history for user — delegate via Facade."""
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


