"""Telegram Command Handlers - Cung cấp logic định tuyến cho TelegramBot."""

import logging
from aiogram import Dispatcher
from aiogram.filters import Command
from aiogram.types import Message

logger = logging.getLogger(__name__)

def setup_handlers(dp: Dispatcher, bot_instance):
    """Đăng ký các lệnh cơ bản và message handler cho Telegram Bot.
    
    Args:
        dp: Dispatcher của aiogram
        bot_instance: Instance của TelegramBot
    """
    
    @dp.message(Command("start"))
    async def handle_start(message: Message):
        """Handle /start command."""
        await message.answer(
            "👋 Xin chào! Tôi là AI Agent.\n\n"
            "Bạn có thể gửi tin nhắn cho tôi và tôi sẽ hỗ trợ bạn.\n"
            "Dùng /help để xem hướng dẫn."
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
        from agent.services.pairing import get_pairing_service
        pairing = get_pairing_service()

        if not pairing.is_paired("telegram", user_id):
            await message.answer(
                "⚠️ Bạn chưa liên kết với dashboard. Vui lòng chat `/pair <code>` để bắt đầu."
            )
            return
        success = await bot_instance.clear_history(user_id)
        if success:
            await message.answer("🗑️ Đã xóa lịch sử chat. Bắt đầu cuộc trò chuyện mới!")
        else:
            await message.answer("⚠️ Không thể xóa lịch sử. Thử lại sau.")

    @dp.message(Command("pair"))
    async def handle_pair(message: Message):
        """Handle /pair <code> — liên kết user với dashboard."""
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

        from agent.services.pairing import get_pairing_service
        from agent.services.event_bus import get_event_bus, Event

        pairing = get_pairing_service()
        success = pairing.verify_code(code, "telegram", user_id, username)

        if success:
            event_bus = get_event_bus()
            await event_bus.publish(
                Event(
                    type="audit", 
                    data={"action": "user_paired", "platform": "telegram", "chat_id": user_id, "username": username}
                )
            )

        if success:
            await message.answer(
                "✅ Liên kết thành công! Bạn đã được pair với dashboard."
            )
        else:
            await message.answer(
                "❌ Mã không hợp lệ hoặc đã hết hạn.\n"
                "Vui lòng tạo mã mới trên Dashboard."
            )

    @dp.message()
    async def handle_message(message: Message):
        """Handle all text messages with node-level streaming."""
        if not message.text:
            return

        # Pairing guard: nếu đã pair ít nhất 1 user → chỉ respond paired users
        user_id = str(message.from_user.id)

        from agent.services.pairing import get_pairing_service
        pairing = get_pairing_service()

        if not pairing.is_paired("telegram", user_id):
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
