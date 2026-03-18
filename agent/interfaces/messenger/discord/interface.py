"""Discord Bot - Discord messenger interface skeleton using discord.py"""

import logging
from typing import Optional

from agent.interfaces.messenger.base import BaseMessengerBot

logger = logging.getLogger(__name__)


class DiscordBot(BaseMessengerBot):
    """Discord bot skeleton implementation.

    This is a skeleton/stub for Discord bot support.
    To be fully implemented in the future.

    Usage:
        bot = DiscordBot(token="YOUR_BOT_TOKEN")
        await bot.start()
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
        """Initialize DiscordBot.

        Args:
            token: Discord bot token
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
            bot_name="discord",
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

        # discord.py components (lazy initialization)
        self._client = None
        self._running = False

    def _setup_discord(self):
        """Setup discord.py client."""
        try:
            import discord
            from discord import Intents
        except ImportError:
            raise ImportError(
                "discord.py is required. Install with: pip install discord.py>=2.3.0"
            )

        intents = Intents.default()
        intents.message_content = True

        self._client = discord.Client(intents=intents)

        @self._client.event
        async def on_ready():
            """Handle bot ready event."""
            print(f"✅ Discord bot connected as {self._client.user}")

        @self._client.event
        async def on_message(message: discord.Message):
            """Handle incoming messages."""
            # Ignore bot's own messages
            if message.author == self._client.user:
                return

            # Only respond to mentions or DMs
            if not (
                self._client.user.mentioned_in(message) or
                isinstance(message.channel, discord.DMChannel)
            ):
                return

            # Remove mention from message
            content = message.content
            for mention in message.mentions:
                content = content.replace(f"<@{mention.id}>", "").strip()
                content = content.replace(f"<@!{mention.id}>", "").strip()

            if not content:
                await message.reply("👋 Hello! Send a message to chat with AI.")
                return

            user_id = str(message.author.id)
            username = str(message.author)

            # Handle /pair command
            if content.startswith("/pair"):
                await self._handle_pair(message, content, user_id, username)
                return

            if not self.pairing_service or not self.pairing_service.is_paired("discord", user_id):
                await message.reply(
                    "⚠️ You are not linked to dashboard. Please chat `/pair <code>` to start."
                )
                return

            # Send typing indicator
            async with message.channel.typing():
                response = await self.process_message(
                    content,
                    user_id,
                    interface_type="discord",
                    chat_id=user_id,
                )

            # Send response (split if too long)
            await self._send_long_message(message.channel, response)

    async def _handle_pair(
        self, message, content: str, user_id: str, username: str
    ):
        """Handle /pair <code> command."""

        parts = content.strip().split(maxsplit=1)
        if len(parts) < 2 or not parts[1].strip():
            await message.reply(
                "⚠️ Syntax: `/pair <6-digit code>`\n"
                "Get pair code from Dashboard → Channels."
            )
            return

        code = parts[1].strip()

        success = False
        if self.pairing_service:
            success = self.pairing_service.verify_code(code, "discord", user_id, username)

        if success and self.event_bus:
            from agent.services.core.event_bus import Event
            await self.event_bus.publish(
                Event(
                    type="audit",
                    data={"action": "user_paired", "platform": "discord", "chat_id": user_id, "username": username}
                )
            )

        if success:
            await message.reply("✅ Link successful! You are now paired with the dashboard.")
        else:
            await message.reply(
                "❌ Invalid or expired code.\n"
                "Please create a new code on Dashboard."
            )

    async def _send_long_message(self, channel, text: str, max_length: int = 2000):
        """Send a long message by splitting into chunks.

        Args:
            channel: Discord channel
            text: Message text
            max_length: Maximum length per message (Discord limit is 2000)
        """
        if len(text) <= max_length:
            await channel.send(text)
            return

        # Split by length
        chunks = [text[i:i+max_length] for i in range(0, len(text), max_length)]

        for chunk in chunks:
            await channel.send(chunk)

    async def start(self) -> None:
        """Start the Discord bot."""
        if self._running:
            return

        self._setup_discord()
        self._running = True

        # Register with scheduler for notifications
        try:
            await self._client.start(self.token)
        finally:
            self._running = False

    async def stop(self) -> None:
        """Stop the Discord bot."""
        if not self._running:
            return

        self._running = False

        if self._client:
            await self._client.close()

    async def _send_message(self, user_id: str, message: str) -> None:
        """Send a DM to a user.

        Args:
            user_id: Discord user ID
            message: Message to send
        """
        if self._client:
            try:
                user = await self._client.fetch_user(int(user_id))
                if user:
                    await user.send(message)
            except Exception as e:
                logger.error("Failed to send Discord message to %s: %s", user_id, e)

    async def send_notification(self, chat_id: str, message: str) -> None:
        """Send notification with long message support.

        Args:
            chat_id: Discord user ID
            message: Message text (Markdown supported by Discord)
        """
        if self._client:
            try:
                user = await self._client.fetch_user(int(chat_id))
                if user:
                    await self._send_long_message(user, message)
            except Exception as e:
                logger.error("Failed to send Discord notification to %s: %s", chat_id, e)


def create_discord_bot(**kwargs) -> DiscordBot:
    """Factory function for BotManager.

    Args:
        **kwargs: Arguments for DiscordBot

    Returns:
        DiscordBot instance
    """
    return DiscordBot(**kwargs)
