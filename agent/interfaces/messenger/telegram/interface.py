"""Telegram Bot - Telegram messenger interface using aiogram"""

import logging
import random
from typing import Optional

from agent.interfaces.messenger.base import BaseMessengerBot
from agent.interfaces.messenger.telegram.sender import TelegramSender

logger = logging.getLogger(__name__)

LOADING_MESSAGES = [
    "⏳ Đang xử lý...",
    "🤔 Đang suy nghĩ...",
    "🚀 Đang khởi động...",
    "🔍 Đang tìm kiếm...",
    "🧠 Đang kích hoạt nơ-ron...",
    "Đợi xíu nhé...",
    "Loading...",
]

FINALIZING_MESSAGES = [
    "✍️ Đang viết câu trả lời...",
    "📝 Đang tổng hợp...",
    "💡 Đã tìm ra câu trả lời...",
    "Thinking...",
    "Đang gõ...",
    "Sắp xong rồi...",
]


class TelegramBot(BaseMessengerBot):
    """Telegram bot implementation using aiogram.

    Usage:
        bot = TelegramBot(token="YOUR_BOT_TOKEN")
        await bot.start()  # Runs polling mode

    Or with BotManager:
        manager = get_bot_manager()
        manager.register("telegram", TelegramBot, token="...")
        await manager.start("telegram")
    """

    def __init__(
        self,
        token: Optional[str] = None,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        working_dir: str = ".",
        recursion_limit: Optional[int] = None,
        config_store=None,
        secret_store=None,
        pairing_service=None,
        event_bus=None,
        facade=None,
        interface_profile=None,
    ):
        """Initialize TelegramBot.

        Args:
            token: Telegram bot token from @BotFather
            provider: LLM provider
            model: Model name
            working_dir: Working directory
            recursion_limit: Max recursion for agent
            config_store: Injected ConfigStore instance
            secret_store: Deprecated, ignored. Kept for backward compat.
            pairing_service: Injected PairingService instance
            event_bus: Injected EventBus instance
            interface_profile: Optional InterfaceProfile for tool filtering
        """
        super().__init__(
            bot_name="telegram",
            token=token,
            provider=provider,
            model=model,
            working_dir=working_dir,
            recursion_limit=recursion_limit,
            config_store=config_store,
            secret_store=secret_store,
            facade=facade,
            interface_profile=interface_profile,
        )

        self.pairing_service = pairing_service
        self.event_bus = event_bus

        # Trim settings: YAML override > defaults từ config.py
        from agent.config import settings as _s

        self._trim_enabled: bool = _s.bots.telegram.trim.enabled
        self._trim_max_tokens: int = _s.bots.telegram.trim.max_tokens
        self._trim_strategy: str = _s.bots.telegram.trim.strategy

        if config_store:
            self._trim_enabled = config_store.get(
                "bots.telegram.trim.enabled", _s.bots.telegram.trim.enabled
            )
            self._trim_max_tokens = config_store.get(
                "bots.telegram.trim.max_tokens", _s.bots.telegram.trim.max_tokens
            )
            self._trim_strategy = config_store.get(
                "bots.telegram.trim.strategy", _s.bots.telegram.trim.strategy
            )

        # aiogram components (lazy initialization)
        self._bot = None
        self._dp = None
        self._sender = None  # TelegramSender (created in _setup_aiogram)
        self._running = False

    def _setup_aiogram(self):
        """Setup aiogram bot and dispatcher."""
        try:
            from aiogram import Bot, Dispatcher
            from aiogram.filters import Command
            from aiogram.types import Message
        except ImportError:
            raise ImportError(
                "aiogram is required. Install with: pip install aiogram>=3.4.0"
            )

        self._bot = Bot(token=self.token)
        self._dp = Dispatcher()
        self._sender = TelegramSender(self._bot)

        # Register command handlers
        from agent.interfaces.messenger.telegram.bot import setup_handlers
        setup_handlers(self._dp, self)

    async def _trim_if_needed(self, user_id: str) -> None:
        """Trim messages before calling agent if trim is enabled."""
        if not self._trim_enabled:
            return
        await self.trim_thread_messages(
            user_id,
            max_tokens=self._trim_max_tokens,
            strategy=self._trim_strategy,
        )

    async def _handle_message_stream(
        self,
        text: str,
        user_id: str,
        chat_id: int,
        bot,
    ) -> None:
        """Handle message with node-level streaming.

        Flow:
        1. Send status message placeholder
        2. Stream through each node, accumulate status lines (overlapping)
        3. When final answer received → delete status, send result via _send_long_message

        Status message will display in accumulated form:
            ⏳ Processing...
            🔧 web_search ✅
            🔧 code_execution
        """
        # Trim messages cũ trước khi gọi agent
        await self._trim_if_needed(user_id)

        # Send placeholder
        loading_text = random.choice(LOADING_MESSAGES)
        status_msg = await bot.send_message(chat_id, loading_text)
        status_lines: list[str] = [loading_text]
        last_status_text = loading_text
        final_text = ""
        # Track tool names pending results
        pending_tools: list[str] = []
        has_final_status = False

        async for event in self.astream_message(
            text,
            user_id,
            interface_type="telegram",
            chat_id=str(chat_id),
        ):
            msgs = event.get("messages", [])
            if not msgs:
                continue

            last_msg = msgs[-1]
            event_type, tool_names = self.classify_stream_event(last_msg)

            if event_type == "final":
                if not has_final_status:
                    final_msg = random.choice(FINALIZING_MESSAGES)
                    status_lines.append(f"\n{final_msg}")
                    new_text = "\n".join(status_lines)
                    if new_text != last_status_text:
                        await self._edit_message_safe(
                            chat_id, status_msg.message_id, new_text
                        )
                        last_status_text = new_text
                    has_final_status = True
                final_text = last_msg.content or ""
            elif event_type == "tool_call":
                # Display text response (if any) before tool list
                ai_text = ""
                if isinstance(last_msg.content, str):
                    ai_text = last_msg.content.strip()
                elif isinstance(last_msg.content, list):
                    # content can be list[dict] with type="text"
                    ai_text = " ".join(
                        part.get("text", "")
                        for part in last_msg.content
                        if isinstance(part, dict) and part.get("type") == "text"
                    ).strip()
                if ai_text:
                    status_lines.append(f"\n💬 {ai_text}")
                # Add line for each tool being called
                for name in tool_names:
                    status_lines.append(f"🔧 {name}")
                pending_tools = list(tool_names)
                new_text = "\n".join(status_lines)
                if new_text != last_status_text:
                    await self._edit_message_safe(
                        chat_id, status_msg.message_id, new_text
                    )
                    last_status_text = new_text
            elif event_type == "tool_result":
                # Mark tools complete: add ✅ to end of 🔧 line
                if pending_tools:
                    for name in pending_tools:
                        # Find "🔧 name" line and add " ✅"
                        for i in range(len(status_lines) - 1, -1, -1):
                            if status_lines[i] == f"🔧 {name}":
                                status_lines[i] = f"🔧 {name} ✅"
                                break
                    pending_tools.clear()
                elif tool_names:
                    for name in tool_names:
                        for i in range(len(status_lines) - 1, -1, -1):
                            if status_lines[i] == f"🔧 {name}":
                                status_lines[i] = f"🔧 {name} ✅"
                                break
                new_text = "\n".join(status_lines)
                if new_text != last_status_text:
                    await self._edit_message_safe(
                        chat_id, status_msg.message_id, new_text
                    )
                    last_status_text = new_text

        # Delete status message
        try:
            await bot.delete_message(chat_id, status_msg.message_id)
        except Exception:
            pass  # Ignore if message already deleted

        # Send final answer
        if final_text and final_text.strip():
            await self._send_long_message(chat_id, final_text)
        else:
            await bot.send_message(
                chat_id, "🤔 Tôi không có phản hồi cho tin nhắn này."
            )

    async def _handle_message_fallback(
        self,
        message,
        user_id: str,
        chat_id: int,
        bot,
    ) -> None:
        """Fallback: use process_message (invoke) when streaming fails."""
        from aiogram.utils.chat_action import ChatActionSender

        # Trim messages cũ trước khi gọi agent
        await self._trim_if_needed(user_id)

        async with ChatActionSender.typing(
            bot=bot, chat_id=chat_id, interval=4.0
        ):
            response = await self.process_message(
                message.text,
                user_id,
                interface_type="telegram",
                chat_id=str(chat_id),
            )

        if response and response.strip():
            await self._send_long_message(chat_id, response)
        else:
            await bot.send_message(
                chat_id, "🤔 Tôi không có phản hồi cho tin nhắn này."
            )

    async def _edit_message_safe(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        parse_mode: str | None = None,
        max_retries: int = 3,
    ) -> bool:
        """Edit message safely — delegates to TelegramSender."""
        if not self._sender:
            return False
        return await self._sender.edit_message_safe(
            chat_id, message_id, text, parse_mode, max_retries
        )

    async def _send_long_message(
        self,
        chat_id: int,
        text: str,
        max_length: int = 4096,
    ):
        """Send long message — delegates to TelegramSender."""
        if self._sender:
            await self._sender.send_long_message(chat_id, text, max_length)

    async def start(self) -> None:
        """Start the Telegram bot in polling mode."""
        if self._running:
            return

        self._setup_aiogram()
        self._running = True

        # Register with scheduler to receive notifications
        try:
            await self._dp.start_polling(self._bot)
        finally:
            self._running = False

    async def stop(self) -> None:
        """Stop the Telegram bot."""
        if not self._running:
            return

        self._running = False

        if self._dp:
            await self._dp.stop_polling()

        if self._bot:
            await self._bot.session.close()

    async def _send_message(self, user_id: str, message: str) -> None:
        """Send a message to a user.

        Args:
            user_id: Telegram user/chat ID
            message: Message to send
        """
        if self._bot:
            await self._bot.send_message(
                chat_id=int(user_id),
                text=message
            )

    async def send_notification(self, chat_id: str, message: str) -> None:
        """Gửi notification với rich formatting (Markdown→HTML + split).

        Override từ BaseMessengerBot để dùng _send_long_message
        thay vì plain text.

        Args:
            chat_id: Telegram chat ID
            message: Markdown message to send
        """
        if self._bot:
            await self._send_long_message(int(chat_id), message)


def create_telegram_bot(**kwargs) -> TelegramBot:
    """Factory function for BotManager.

    Args:
        **kwargs: Arguments for TelegramBot

    Returns:
        TelegramBot instance
    """
    return TelegramBot(**kwargs)
