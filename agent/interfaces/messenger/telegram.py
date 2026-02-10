"""Telegram Bot - Telegram messenger interface using aiogram"""

import asyncio
import logging
import random
from typing import Optional

from agent.interfaces.messenger.base import BaseMessengerBot
from agent.interfaces.messenger.formatter import (
    markdown_to_telegram_html,
    split_html_message,
)
from agent.services.config_store import get_config_store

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
    ):
        """Initialize TelegramBot.

        Args:
            token: Telegram bot token from @BotFather
            provider: LLM provider
            model: Model name
            working_dir: Working directory
            recursion_limit: Max recursion for agent
        """
        super().__init__(
            provider=provider,
            model=model,
            working_dir=working_dir,
            recursion_limit=recursion_limit,
        )

        self._bot_name = "telegram"

        # Get token from param or config
        config_store = get_config_store()
        self.token = token or config_store.get("bots.telegram.token", "")

        if not self.token:
            raise ValueError(
                "Telegram bot token is required. "
                "Set it via config or pass as parameter."
            )

        # Trim settings: YAML override > defaults từ config.py
        from agent.config import settings as _s

        self._trim_enabled: bool = config_store.get(
            "bots.telegram.trim.enabled", _s.bots.telegram.trim.enabled
        )
        self._trim_max_tokens: int = config_store.get(
            "bots.telegram.trim.max_tokens", _s.bots.telegram.trim.max_tokens
        )
        self._trim_strategy: str = config_store.get(
            "bots.telegram.trim.strategy", _s.bots.telegram.trim.strategy
        )

        # aiogram components (lazy initialization)
        self._bot = None
        self._dp = None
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

        # Register handlers
        @self._dp.message(Command("start"))
        async def handle_start(message: Message):
            """Handle /start command."""
            await message.answer(
                "👋 Xin chào! Tôi là AI Agent.\n\n"
                "Bạn có thể gửi tin nhắn cho tôi và tôi sẽ hỗ trợ bạn.\n"
                "Dùng /help để xem hướng dẫn."
            )

        @self._dp.message(Command("help"))
        async def handle_help(message: Message):
            """Handle /help command."""
            help_text = (
                "📖 *Hướng dẫn sử dụng:*\n\n"
                "• Gửi tin nhắn bất kỳ để chat với AI\n"
                "• AI có thể thực thi code, tạo file, tìm kiếm web\n"
                "• Mỗi user có session riêng biệt\n\n"
                "*Commands:*\n"
                "/start \\- Bắt đầu chat\n"
                "/help \\- Xem hướng dẫn\n"
                "/clear \\- Xóa lịch sử chat\n"
                "/pair <code> \\- Liên kết với dashboard"
            )
            await message.answer(help_text, parse_mode="MarkdownV2")

        @self._dp.message(Command("clear"))
        async def handle_clear(message: Message):
            """Handle /clear command - reset conversation."""
            user_id = str(message.from_user.id)
            from agent.services.pairing import get_pairing_service
            pairing = get_pairing_service()

            if not pairing.is_paired("telegram", user_id):
                await message.answer(
                    "⚠️ Bạn chưa liên kết với dashboard. Vui lòng chat `/pair <code>` để bắt đầu."
                )
                return
            success = await self.clear_history(user_id)
            if success:
                await message.answer("🗑️ Đã xóa lịch sử chat. Bắt đầu cuộc trò chuyện mới!")
            else:
                await message.answer("⚠️ Không thể xóa lịch sử. Thử lại sau.")

        @self._dp.message(Command("pair"))
        async def handle_pair(message: Message):
            """Handle /pair <code> — liên kết user với dashboard."""
            from agent.services.pairing import get_pairing_service

            args = message.text.strip().split(maxsplit=1)
            if len(args) < 2 or not args[1].strip():
                await message.answer(
                    "⚠️ Cú pháp: /pair <mã 6 số>\n"
                    "Lấy mã pair trên Dashboard → Channels."
                )
                return

            code = args[1].strip()
            user_id = str(message.from_user.id)
            username = message.from_user.username or message.from_user.full_name or ""

            pairing = get_pairing_service()
            success = pairing.verify_code(code, "telegram", user_id, username)

            if success:
                await message.answer(
                    "✅ Liên kết thành công! Bạn đã được pair với dashboard."
                )
                # Publish audit event
                from agent.services.event_bus import Event, get_event_bus
                event_bus = get_event_bus()
                await event_bus.publish(Event(
                    type="audit",
                    data={
                        "action": "user_paired",
                        "channel": "telegram",
                        "chat_id": user_id,
                        "username": username,
                    },
                ))
            else:
                await message.answer(
                    "❌ Mã không hợp lệ hoặc đã hết hạn.\n"
                    "Vui lòng tạo mã mới trên Dashboard."
                )

        @self._dp.message()
        async def handle_message(message: Message):
            """Handle all text messages with node-level streaming."""
            if not message.text:
                return

            # Pairing guard: nếu đã pair ít nhất 1 user → chỉ respond paired users
            from agent.services.pairing import get_pairing_service
            pairing = get_pairing_service()
            user_id = str(message.from_user.id)

            if not pairing.is_paired("telegram", user_id):
                await message.answer(
                    "⚠️ Bạn chưa liên kết với dashboard. Vui lòng chat `/pair <code>` để bắt đầu."
                )
                return

            chat_id = message.chat.id
            bot = message.bot

            try:
                await self._handle_message_stream(
                    message.text, user_id, chat_id, bot
                )
            except Exception as e:
                logger.error(
                    "Streaming failed, falling back to invoke: %s",
                    e,
                    exc_info=True,
                )
                await self._handle_message_fallback(
                    message, user_id, chat_id, bot
                )

    async def _trim_if_needed(self, user_id: str) -> None:
        """Trim messages trước khi gọi agent nếu trim enabled."""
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
        """Xử lý message với node-level streaming.

        Flow:
        1. Gửi status message placeholder
        2. Stream qua từng node, tích lũy status lines (chồng lên nhau)
        3. Khi có final answer → xóa status, gửi kết quả qua _send_long_message

        Status message sẽ hiển thị dạng tích lũy:
            ⏳ Đang xử lý...
            🔧 web_search ✅
            🔧 code_execution
        """
        # Trim messages cũ trước khi gọi agent
        await self._trim_if_needed(user_id)

        # Gửi placeholder
        loading_text = random.choice(LOADING_MESSAGES)
        status_msg = await bot.send_message(chat_id, loading_text)
        status_lines: list[str] = [loading_text]
        last_status_text = loading_text
        final_text = ""
        # Track tool names đang chờ kết quả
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
                # Thêm dòng cho mỗi tool đang gọi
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
                # Đánh dấu tools hoàn tất: thêm ✅ vào cuối dòng 🔧
                if pending_tools:
                    for name in pending_tools:
                        # Tìm dòng "🔧 name" và thêm " ✅"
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

        # Xóa status message
        try:
            await bot.delete_message(chat_id, status_msg.message_id)
        except Exception:
            pass  # Ignore nếu message đã bị xóa

        # Gửi final answer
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
        """Fallback: dùng process_message (invoke) khi streaming fail."""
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
        """Edit message an toàn với retry khi bị rate limit.

        Args:
            chat_id: Chat ID
            message_id: Message ID cần edit
            text: Nội dung mới
            parse_mode: Parse mode (HTML, MarkdownV2, None)
            max_retries: Số lần retry tối đa

        Returns:
            True nếu edit thành công, False nếu thất bại
        """
        for attempt in range(max_retries):
            try:
                await self._bot.edit_message_text(
                    text=text,
                    chat_id=chat_id,
                    message_id=message_id,
                    parse_mode=parse_mode,
                )
                return True
            except Exception as e:
                error_msg = str(e).lower()
                # Message not modified — text giống hệt, skip
                if "message is not modified" in error_msg:
                    return True
                # Rate limited — chờ rồi retry
                if "retry after" in error_msg:
                    retry_after = self._parse_retry_after(str(e))
                    logger.warning(
                        "Rate limited, retrying after %ds (attempt %d/%d)",
                        retry_after,
                        attempt + 1,
                        max_retries,
                    )
                    await asyncio.sleep(retry_after)
                    continue
                # Lỗi khác — log và dừng
                logger.warning("Failed to edit message: %s", e)
                return False
        return False

    @staticmethod
    def _parse_retry_after(error_text: str) -> int:
        """Parse số giây retry từ Telegram error message."""
        import re

        match = re.search(r"retry after (\d+)", error_text.lower())
        if match:
            return int(match.group(1))
        return 5  # Default 5s

    async def _send_html(self, chat_id: int, html_text: str) -> None:
        """Gửi HTML message với fallback khi parse lỗi.

        Nếu Telegram reject HTML (tag không hợp lệ, etc.),
        tự động retry với parse_mode=None (plain text).
        """
        try:
            await self._bot.send_message(
                chat_id=chat_id,
                text=html_text,
                parse_mode="HTML",
            )
        except Exception as e:
            error_msg = str(e).lower()
            if "parse" in error_msg or "can't" in error_msg or "bad request" in error_msg:
                logger.warning(
                    "Telegram rejected HTML, falling back to plain text: %s", e
                )
                # Fallback: gửi lại không parse HTML
                await self._bot.send_message(
                    chat_id=chat_id,
                    text=html_text,
                    parse_mode=None,
                )
            else:
                raise

    async def _send_long_message(
        self,
        chat_id: int,
        text: str,
        max_length: int = 4096,
    ):
        """Gửi message dài bằng cách convert Markdown→HTML rồi split thông minh.

        Flow:
        1. Convert toàn bộ Markdown → Telegram HTML
        2. Split HTML theo block boundaries (không cắt giữa code blocks)
        3. Gửi từng chunk với fallback khi HTML invalid

        Args:
            chat_id: Telegram chat ID
            text: Raw Markdown text từ agent
            max_length: Giới hạn ký tự mỗi message (Telegram = 4096)
        """
        # 1. Convert Markdown → HTML trước, rồi mới split
        html_text = markdown_to_telegram_html(text)

        # 2. Split theo block boundaries
        chunks = split_html_message(html_text, max_length)

        # 3. Gửi từng chunk
        for chunk in chunks:
            await self._send_html(chat_id, chunk)
            if len(chunks) > 1:
                await asyncio.sleep(0.5)  # Rate limiting

    async def start(self) -> None:
        """Start the Telegram bot in polling mode."""
        if self._running:
            return

        self._setup_aiogram()
        self._running = True

        # Đăng ký với scheduler để nhận notification
        self._register_scheduler_notifier()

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
