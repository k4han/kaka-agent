"""Telegram Sender — Handles formatting, sending, retry for Telegram messages.

Separated from TelegramBot to reduce responsibilities (SRP).
Handles: HTML formatting, split message, retry on rate limit, fallback.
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
        """Edit message safely with retry on rate limit.

        Returns:
            True if edit successful, False if failed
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
                # Message not modified — text identical, skip
                if "message is not modified" in error_msg:
                    return True
                # Rate limited — wait then retry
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
                # Other error — log and stop
                logger.warning("Failed to edit message: %s", e)
                return False
        return False

    @staticmethod
    def _parse_retry_after(error_text: str) -> int:
        """Parse retry seconds from Telegram error message."""
        match = re.search(r"retry after (\d+)", error_text.lower())
        if match:
            return int(match.group(1))
        return 5  # Default 5s

    async def send_html(self, chat_id: int, html_text: str) -> None:
        """Send HTML message with fallback on parse error.

        If Telegram rejects HTML (invalid tags, etc.),
        automatically retry with parse_mode=None (plain text).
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
                # Fallback: send again without HTML parsing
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
        """Send long message by converting Markdown→HTML then splitting intelligently.

        Flow:
        1. Convert entire Markdown → Telegram HTML
        2. Split HTML by block boundaries (don't cut in code blocks)
        3. Send each chunk with fallback when HTML invalid
        """
        # 1. Convert Markdown → HTML first, then split
        html_text = markdown_to_telegram_html(text)

        # 2. Split theo block boundaries
        chunks = split_html_message(html_text, max_length)

        # 3. Send each chunk
        for chunk in chunks:
            await self.send_html(chat_id, chunk)
            if len(chunks) > 1:
                await asyncio.sleep(0.5)  # Rate limiting
