"""Bot Lifecycle Manager - Quản lý vòng đời start/stop/restart của bots."""

import asyncio
import logging
from datetime import datetime
from typing import Any, Dict, Optional

from agent.services.bots.bot_types import BotInfo, BotStatus

logger = logging.getLogger(__name__)


class BotLifecycleManager:
    """Quản lý vòng đời của bots: start, stop, restart, shutdown.

    Delegated hoàn toàn lifecycle management cho InterfaceRegistry.
    """

    def __init__(self, interface_registry: Any, event_bus: Any = None):
        """Khởi tạo BotLifecycleManager.

        Args:
            interface_registry: InterfaceRegistry để delegate việc start/stop bots
            event_bus: EventBus để publish bot status events
        """
        self._interface_registry = interface_registry
        self._event_bus = event_bus
        self._listener_task: Optional[asyncio.Task] = None

    async def _publish_bot_event(self, name: str, action: str, info: BotInfo) -> None:
        """Publish bot status event đến EventBus."""
        bus = self._event_bus
        if bus is None:
            return

        try:
            from agent.services.core.event_bus import Event

            await bus.publish(
                Event(
                    type="bot-status",
                    data={
                        "name": name,
                        "action": action,
                        "status": info.status.value,
                        "error": info.error,
                        "message_count": info.message_count,
                        "started_at": info.started_at.isoformat()
                        if info.started_at
                        else None,
                    },
                )
            )
        except Exception:
            pass  # EventBus failure không nên break bot lifecycle

    async def start(self, name: str, bots: Dict[str, BotInfo], registry: Any) -> BotInfo:
        """Start một bot đã registered.

        Args:
            name: Tên bot
            bots: Dict chứa BotInfo của tất cả bots
            registry: BotRegistry để lấy bot instance

        Returns:
            BotInfo với status cập nhật

        Raises:
            ValueError: Nếu bot chưa registered
        """
        if name not in bots:
            raise ValueError(f"Bot '{name}' is not registered")

        info = bots[name]

        if info.status == BotStatus.RUNNING:
            return info

        info.status = BotStatus.STARTING
        info.error = None

        try:
            bot = registry.get_instance(
                name,
                pairing_service=getattr(registry, "_pairing_service", None),
                event_bus=self._event_bus,
            )

            # Delegate hoàn toàn cho InterfaceRegistry
            await self._interface_registry.register(name, bot, auto_start=True)

            # Detect immediate startup failures
            tasks = getattr(self._interface_registry, "_tasks", {})
            task = tasks.get(name) if isinstance(tasks, dict) else None
            if isinstance(task, asyncio.Task):
                await asyncio.sleep(0)
                if task.done():
                    exc = task.exception()
                    if exc:
                        raise exc

            info.status = BotStatus.RUNNING
            info.started_at = datetime.now()
            await self._publish_bot_event(name, "started", info)

        except Exception as e:
            info.status = BotStatus.ERROR
            info.error = str(e)
            await self._publish_bot_event(name, "error", info)
            # Không re-raise để caller nhận được BotInfo với status ERROR

        return info

    async def stop(self, name: str, bots: Dict[str, BotInfo]) -> BotInfo:
        """Stop một bot đang chạy.

        Args:
            name: Tên bot
            bots: Dict chứa BotInfo của tất cả bots

        Returns:
            BotInfo với status cập nhật

        Raises:
            ValueError: Nếu bot chưa registered
        """
        if name not in bots:
            raise ValueError(f"Bot '{name}' is not registered")

        info = bots[name]

        if info.status != BotStatus.RUNNING:
            return info

        info.status = BotStatus.STOPPING

        try:
            # Delegate stopping hoàn toàn cho InterfaceRegistry
            await self._interface_registry.stop(name)

            info.status = BotStatus.STOPPED
            info.started_at = None
            await self._publish_bot_event(name, "stopped", info)

        except Exception as e:
            info.status = BotStatus.ERROR
            info.error = str(e)
            await self._publish_bot_event(name, "error", info)
            raise

        return info

    async def restart(self, name: str, bots: Dict[str, BotInfo], registry: Any) -> BotInfo:
        """Restart một bot.

        Args:
            name: Tên bot
            bots: Dict chứa BotInfo của tất cả bots
            registry: BotRegistry để lấy bot instance

        Returns:
            BotInfo với status cập nhật
        """
        await self.stop(name, bots)
        return await self.start(name, bots, registry)

    async def stop_all(self, bots: Dict[str, BotInfo]) -> None:
        """Stop tất cả bots đang chạy với timeout.

        Args:
            bots: Dict chứa BotInfo của tất cả bots
        """
        try:
            await asyncio.wait_for(self._stop_all_inner(bots), timeout=10.0)
        except asyncio.TimeoutError:
            logger.warning("Timeout stopping bots, force cancelling...")
            # Clear instances nếu timeout
            if hasattr(registry, "instances"):
                registry.instances.clear()

    async def _stop_all_inner(self, bots: Dict[str, BotInfo]) -> None:
        """Inner method - stop từng bot.

        Args:
            bots: Dict chứa BotInfo của tất cả bots
        """
        for name, info in list(bots.items()):
            if info.status == BotStatus.RUNNING:
                await self.stop(name, bots)

    async def shutdown(self, bots: Dict[str, BotInfo], registry: Any) -> None:
        """Shutdown toàn bộ hệ thống bot.

        Args:
            bots: Dict chứa BotInfo của tất cả bots
            registry: BotRegistry để clear instances
        """
        await self.stop_all(bots)

        # Cleanup listener task nếu có
        if self._listener_task and not self._listener_task.done():
            self._listener_task.cancel()
            try:
                await asyncio.wait_for(asyncio.shield(self._listener_task), timeout=2.0)
            except (asyncio.CancelledError, asyncio.TimeoutError):
                pass
        self._listener_task = None

        # Clear registry instances
        if hasattr(registry, "instances"):
            registry.instances.clear()
