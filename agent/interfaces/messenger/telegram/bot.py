"""Telegram Command Handlers - Provides routing logic for TelegramBot."""

import logging

from aiogram import Dispatcher
from aiogram.filters import Command
from aiogram.types import Message

from agent.services.core.event_bus import Event

logger = logging.getLogger(__name__)

def setup_handlers(dp: Dispatcher, bot_instance):
    """Register basic commands and message handler for Telegram Bot.

    Args:
        dp: aiogram Dispatcher
        bot_instance: TelegramBot instance
    """

    @dp.message(Command("start"))
    async def handle_start(message: Message):
        """Handle /start command."""
        await message.answer(
            "👋 Hello! I am an AI Agent.\n\n"
            "You can send me a message and I will help you.\n"
            "Use /help to see instructions."
        )

    @dp.message(Command("help"))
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

    @dp.message(Command("clear"))
    async def handle_clear(message: Message):
        """Handle /clear command - reset conversation."""
        user_id = str(message.from_user.id)
        pairing = getattr(bot_instance, "pairing_service", None)

        if pairing and not pairing.is_paired("telegram", user_id):
            await message.answer(
                "⚠️ Bạn chưa liên kết với dashboard. Vui lòng chat `/pair <code>` để bắt đầu."
            )
            return
        success = await bot_instance.clear_history(user_id)
        if success:
            await message.answer("🗑️ Chat history cleared. Start a new conversation!")
        else:
            await message.answer("⚠️ Cannot clear history. Try again later.")

    @dp.message(Command("pair"))
    async def handle_pair(message: Message):
        """Handle /pair <code> — link user with dashboard."""
        args = message.text.strip().split(maxsplit=1)
        if len(args) < 2 or not args[1].strip():
            await message.answer(
                "⚠️ Syntax: /pair <6-digit code>\n"
                "Get pair code from Dashboard → Channels."
            )
            return

        code = args[1].strip()
        user_id = str(message.from_user.id)
        username = message.from_user.username or message.from_user.full_name or ""

        pairing = getattr(bot_instance, "pairing_service", None)
        event_bus = getattr(bot_instance, "event_bus", None)

        success = False
        if pairing:
            success = pairing.verify_code(code, "telegram", user_id, username)

        if success and event_bus:
            await event_bus.publish(
                Event(
                    type="audit",
                    data={"action": "user_paired", "platform": "telegram", "chat_id": user_id, "username": username}
                )
            )

        if success:
            await message.answer(
                "✅ Link successful! You are now paired with the dashboard."
            )
        else:
            await message.answer(
                "❌ Invalid or expired code.\n"
                "Please create a new code on Dashboard."
            )

    @dp.message()
    async def handle_message(message: Message):
        """Handle all text messages with node-level streaming."""
        if not message.text:
            return

        # Pairing guard: if at least 1 user paired → only respond to paired users
        user_id = str(message.from_user.id)

        pairing = getattr(bot_instance, "pairing_service", None)

        if pairing and not pairing.is_paired("telegram", user_id):
            await message.answer(
                "⚠️ Bạn chưa liên kết với dashboard. Vui lòng chat `/pair <code>` để bắt đầu."
            )
            return

        chat_id = message.chat.id
        bot = message.bot

        try:
            await bot_instance._handle_message_stream(
                message.text, user_id, chat_id, bot
            )
        except Exception as e:
            logger.error(
                "Streaming failed, falling back to invoke: %s",
                e,
                exc_info=True,
            )
            await bot_instance._handle_message_fallback(
                message, user_id, chat_id, bot
            )
