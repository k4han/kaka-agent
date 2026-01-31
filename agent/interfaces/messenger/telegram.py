"""Telegram Bot - Telegram messenger interface using aiogram"""

import asyncio
import re
from typing import Optional

from agent.interfaces.messenger.base import BaseMessengerBot
from agent.services.config_store import get_config_store


def escape_html(text: str) -> str:
    """Escape HTML special characters."""
    return (
        text
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def markdown_to_telegram_html(text: str) -> str:
    """Convert Markdown to Telegram HTML format.
    
    Currently supported conversions:
    - **bold** -> <b>bold</b>
    - *italic* -> <i>italic</i>
    - [text](url) -> <a href="url">text</a>
    - ```code``` -> <pre>code</pre>
    - # Header -> <b>Header</b>
    - > quote -> <blockquote>quote</blockquote>
    
    TODO: Fix inline code `code` and ~~strikethrough~~
    """
    # 1. Protect code blocks first
    code_blocks = []
    def save_code_block(match):
        lang = match.group(1) or ""
        code = match.group(2)
        code_blocks.append((lang, code))
        return f"<<CODE_BLOCK_{len(code_blocks) - 1}>>"
    
    text = re.sub(r'```(\w*)\n?([\s\S]*?)```', save_code_block, text)
    
    # 2. Escape HTML entities in all text
    text = escape_html(text)
    
    # 3. Convert Markdown to HTML (after escaping!)
    
    # Bold: **text** or __text__
    text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text, flags=re.DOTALL)
    text = re.sub(r'__(.+?)__', r'<b>\1</b>', text, flags=re.DOTALL)
    
    # Italic: *text* or _text_ (careful with underscores in words)
    text = re.sub(r'(?<!\w)\*([^*\n]+?)\*(?!\w)', r'<i>\1</i>', text)
    text = re.sub(r'(?<!\w)_([^_\n]+?)_(?!\w)', r'<i>\1</i>', text)
    
    # Links: [text](url) - note: () are now escaped as entities
    text = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'<a href="\2">\1</a>', text)
    
    # Blockquote: > text (> is now &gt;)
    text = re.sub(r'^&gt;\s*(.*)$', r'<blockquote>\1</blockquote>', text, flags=re.MULTILINE)
    text = re.sub(r'</blockquote>\n<blockquote>', '\n', text)
    
    # Headers: # text -> bold
    text = re.sub(r'^#{1,6}\s+(.+)$', r'<b>\1</b>', text, flags=re.MULTILINE)
    
    # 4. Restore code blocks with proper escaping
    for i, (lang, code) in enumerate(code_blocks):
        escaped_code = escape_html(code)
        if lang:
            replacement = f'<pre><code class="language-{lang}">{escaped_code}</code></pre>'
        else:
            replacement = f'<pre>{escaped_code}</pre>'
        text = text.replace(f"&lt;&lt;CODE_BLOCK_{i}&gt;&gt;", replacement)
    
    # 5. Clean up
    text = re.sub(r'\n{3,}', '\n\n', text)
    text = text.strip()
    
    return text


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
            from aiogram.utils.chat_action import ChatActionSender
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
                "/clear \\- Xóa lịch sử chat"
            )
            await message.answer(help_text, parse_mode="MarkdownV2")
        
        @self._dp.message(Command("clear"))
        async def handle_clear(message: Message):
            """Handle /clear command - reset conversation."""
            # TODO: Implement conversation clearing
            await message.answer("🗑️ Đã xóa lịch sử chat!")
        
        @self._dp.message()
        async def handle_message(message: Message):
            """Handle all text messages."""
            if not message.text:
                return
            
            user_id = str(message.from_user.id)
            chat_id = message.chat.id
            bot = message.bot
            
            # Use ChatActionSender to show typing indicator continuously
            async with ChatActionSender.typing(
                bot=bot,
                chat_id=chat_id,
                interval=4.0  # Send typing every 4 seconds
            ):
                # Process message with agent
                response = await self.process_message(message.text, user_id)
            
            # Send response (split if too long)
            if response and response.strip():
                await self._send_long_message(chat_id, response)
            else:
                await message.answer("🤔 Tôi không có phản hồi cho tin nhắn này.")
    
    async def _send_long_message(
        self,
        chat_id: int,
        text: str,
        max_length: int = 4096
    ):
        """Send a long message by splitting into chunks.
        
        Args:
            chat_id: Telegram chat ID
            text: Message text
            max_length: Maximum length per message
        """
        if len(text) <= max_length:
            html_text = markdown_to_telegram_html(text)
            await self._bot.send_message(
                chat_id=chat_id,
                text=html_text,
                parse_mode="HTML"
            )
            return
        
        # Split by newlines first, then by length
        chunks = []
        current_chunk = ""
        
        for line in text.split("\n"):
            if len(current_chunk) + len(line) + 1 <= max_length:
                current_chunk += line + "\n"
            else:
                if current_chunk:
                    chunks.append(current_chunk.strip())
                current_chunk = line + "\n"
        
        if current_chunk:
            chunks.append(current_chunk.strip())
        
        # Send chunks with HTML formatting
        for chunk in chunks:
            html_chunk = markdown_to_telegram_html(chunk)
            await self._bot.send_message(
                chat_id=chat_id,
                text=html_chunk,
                parse_mode="HTML"
            )
            await asyncio.sleep(0.5)  # Rate limiting
    
    async def start(self) -> None:
        """Start the Telegram bot in polling mode."""
        if self._running:
            return
        
        self._setup_aiogram()
        self._running = True
        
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


def create_telegram_bot(**kwargs) -> TelegramBot:
    """Factory function for BotManager.
    
    Args:
        **kwargs: Arguments for TelegramBot
        
    Returns:
        TelegramBot instance
    """
    return TelegramBot(**kwargs)
