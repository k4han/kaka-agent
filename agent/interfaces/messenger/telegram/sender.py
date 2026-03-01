"""Telegram Sender — Xử lý formatting, sending, retry cho Telegram messages.

Tách từ TelegramBot để giảm responsibilities (SRP).
Xử lý: HTML formatting, split message, retry on rate limit, fallback.
"""

import asyncio
import logging
import re

from agent.utils.telegram_formatter import (
    markdown_to_telegram_html,
    split_html_message,
)

logger = logging.getLogger(__name__)


class TelegramSender:
    """Quản lý việc gửi messages cho Telegram bot.
    
    Handles:
    - Markdown → Telegram HTML conversion
    - Smart message splitting (respects code blocks)
    - Retry on rate limit
    - HTML parse error fallback
    - Message editing with safety
    """

    def __init__(self, bot):
        """Initialize TelegramSender.
        
        Args:
            bot: aiogram Bot instance
        """
        self._bot = bot

    async def edit_message_safe(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        parse_mode: str | None = None,
        max_retries: int = 3,
    ) -> bool:
        """Edit message an toàn với retry khi bị rate limit.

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
        match = re.search(r"retry after (\d+)", error_text.lower())
        if match:
            return int(match.group(1))
        return 5  # Default 5s

    async def send_html(self, chat_id: int, html_text: str) -> None:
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

    async def send_long_message(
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
        """
        # 1. Convert Markdown → HTML trước, rồi mới split
        html_text = markdown_to_telegram_html(text)

        # 2. Split theo block boundaries
        chunks = split_html_message(html_text, max_length)

        # 3. Gửi từng chunk
        for chunk in chunks:
            await self.send_html(chat_id, chunk)
            if len(chunks) > 1:
                await asyncio.sleep(0.5)  # Rate limiting
