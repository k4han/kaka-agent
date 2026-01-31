"""Bot Manager - Manages lifecycle of messenger bots"""

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Dict, Optional

from agent.services.config_store import get_config_store


class BotStatus(str, Enum):
    """Bot status enumeration."""
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    ERROR = "error"


@dataclass
class BotInfo:
    """Information about a bot instance."""
    name: str
    status: BotStatus = BotStatus.STOPPED
    error: Optional[str] = None
    started_at: Optional[datetime] = None
    message_count: int = 0
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for API responses."""
        return {
            "name": self.name,
            "status": self.status.value,
            "error": self.error,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "message_count": self.message_count,
        }


class BotManager:
    """Manages lifecycle of multiple messenger bots.
    
    Usage:
        manager = BotManager()
        manager.register("telegram", TelegramBot, token="...")
        await manager.start("telegram")
        await manager.stop("telegram")
    """
    
    def __init__(self):
        """Initialize BotManager."""
        self._bots: Dict[str, BotInfo] = {}
        self._bot_instances: Dict[str, Any] = {}
        self._bot_factories: Dict[str, Callable] = {}
        self._bot_configs: Dict[str, Dict] = {}
        self._tasks: Dict[str, asyncio.Task] = {}
        self._config_store = get_config_store()
    
    def register(
        self,
        name: str,
        bot_factory: Callable,
        **config
    ) -> None:
        """Register a bot factory.
        
        Args:
            name: Bot name (e.g., 'telegram', 'discord')
            bot_factory: Callable that creates bot instance
            **config: Configuration for the bot
        """
        self._bot_factories[name] = bot_factory
        self._bot_configs[name] = config
        self._bots[name] = BotInfo(name=name)
    
    async def start(self, name: str) -> BotInfo:
        """Start a registered bot.
        
        Args:
            name: Bot name
            
        Returns:
            BotInfo with current status
            
        Raises:
            ValueError: If bot not registered
        """
        if name not in self._bot_factories:
            raise ValueError(f"Bot '{name}' is not registered")
        
        info = self._bots[name]
        
        if info.status == BotStatus.RUNNING:
            return info
        
        info.status = BotStatus.STARTING
        info.error = None
        
        try:
            # Create bot instance
            factory = self._bot_factories[name]
            config = self._bot_configs[name]
            bot = factory(**config)
            
            self._bot_instances[name] = bot
            
            # Start bot in background task
            task = asyncio.create_task(self._run_bot(name, bot))
            self._tasks[name] = task
            
            info.status = BotStatus.RUNNING
            info.started_at = datetime.now()
            
        except Exception as e:
            info.status = BotStatus.ERROR
            info.error = str(e)
        
        return info
    
    async def _run_bot(self, name: str, bot: Any) -> None:
        """Run bot in background.
        
        Args:
            name: Bot name
            bot: Bot instance
        """
        try:
            await bot.start()
        except asyncio.CancelledError:
            pass
        except Exception as e:
            info = self._bots.get(name)
            if info:
                info.status = BotStatus.ERROR
                info.error = str(e)
    
    async def stop(self, name: str) -> BotInfo:
        """Stop a running bot.
        
        Args:
            name: Bot name
            
        Returns:
            BotInfo with current status
        """
        if name not in self._bots:
            raise ValueError(f"Bot '{name}' is not registered")
        
        info = self._bots[name]
        
        if info.status != BotStatus.RUNNING:
            return info
        
        info.status = BotStatus.STOPPING
        
        try:
            # Cancel the running task
            if name in self._tasks:
                self._tasks[name].cancel()
                try:
                    await self._tasks[name]
                except asyncio.CancelledError:
                    pass
                del self._tasks[name]
            
            # Stop bot instance
            if name in self._bot_instances:
                bot = self._bot_instances[name]
                if hasattr(bot, "stop"):
                    await bot.stop()
                del self._bot_instances[name]
            
            info.status = BotStatus.STOPPED
            info.started_at = None
            
        except Exception as e:
            info.status = BotStatus.ERROR
            info.error = str(e)
        
        return info
    
    async def restart(self, name: str) -> BotInfo:
        """Restart a bot.
        
        Args:
            name: Bot name
            
        Returns:
            BotInfo with current status
        """
        await self.stop(name)
        return await self.start(name)
    
    def get_status(self, name: str) -> Optional[BotInfo]:
        """Get status of a bot.
        
        Args:
            name: Bot name
            
        Returns:
            BotInfo or None if not found
        """
        return self._bots.get(name)
    
    def get_all_status(self) -> Dict[str, BotInfo]:
        """Get status of all registered bots.
        
        Returns:
            Dictionary of bot name to BotInfo
        """
        return self._bots.copy()
    
    def list_bots(self) -> list:
        """List all registered bot names.
        
        Returns:
            List of bot names
        """
        return list(self._bots.keys())
    
    async def stop_all(self) -> None:
        """Stop all running bots."""
        for name in list(self._bots.keys()):
            if self._bots[name].status == BotStatus.RUNNING:
                await self.stop(name)
    
    def increment_message_count(self, name: str) -> None:
        """Increment message count for a bot.
        
        Args:
            name: Bot name
        """
        if name in self._bots:
            self._bots[name].message_count += 1


# Singleton instance
_bot_manager: Optional[BotManager] = None


def get_bot_manager() -> BotManager:
    """Get the singleton BotManager instance.
    
    Returns:
        BotManager instance
    """
    global _bot_manager
    if _bot_manager is None:
        _bot_manager = BotManager()
    return _bot_manager
