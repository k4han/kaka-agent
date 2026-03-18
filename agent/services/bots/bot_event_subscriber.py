"""Bot Event Subscriber - Xử lý event listening và EventBus integration."""

import asyncio
import inspect
import logging
from contextlib import suppress
from typing import Any, Callable, Dict, Optional

from agent.services.core.event_bus import Event

logger = logging.getLogger(__name__)


class BotEventSubscriber:
    """Quản lý việc subscribe và xử lý events từ EventBus.

    Responsibilities:
    - Subscribe to EventBus
    - Xử lý bot_message_processed events (increment message count)
    - Xử lý send-notification events (gửi notifications)
    - Cleanup listeners khi shutdown
    """

    def __init__(self, event_bus: Any, metrics_callback: Callable[[str], None]):
        """Khởi tạo BotEventSubscriber.

        Args:
            event_bus: EventBus để subscribe
            metrics_callback: Callback để increment message count khi có bot_message_processed
        """
        self._event_bus = event_bus
        self._metrics_callback = metrics_callback
        self._listener_task: Optional[asyncio.Task] = None
        self._pending_listener: Optional[Callable] = None

    def setup_event_listeners(self, bot_registry: Any) -> None:
        """Thiết lập event listeners trên EventBus.

        Args:
            bot_registry: BotRegistry để lấy bot instances gửi notification
        """
        if not self._event_bus:
            return

        async def event_loop():
            subscribe_result = self._event_bus.subscribe()
            queue = await subscribe_result if inspect.isawaitable(subscribe_result) else subscribe_result
            try:
                while True:
                    event = await queue.get()
                    await self._handle_event(event, bot_registry)
                    queue.task_done()
            except asyncio.CancelledError:
                unsubscribe_result = self._event_bus.unsubscribe(queue)
                if inspect.isawaitable(unsubscribe_result):
                    await unsubscribe_result

        # Start listener task
        try:
            task = asyncio.get_running_loop().create_task(event_loop())
            task.add_done_callback(self._on_listener_task_done)
            self._listener_task = task
        except RuntimeError:
            # No running event loop (e.g. during unit tests)
            self._pending_listener = event_loop

    async def _handle_event(self, event: Event, bot_registry: Any) -> None:
        """Xử lý một event từ EventBus.

        Args:
            event: Event từ EventBus
            bot_registry: BotRegistry để lấy bot instances
        """
        event_type = event.type
        data = event.data or {}

        if event_type == "bot_message_processed":
            bot_name = data.get("bot_name")
            if bot_name:
                self._metrics_callback(bot_name)

        elif event_type == "send-notification":
            bot_name = data.get("interface_type")
            chat_id = data.get("chat_id")
            message = data.get("message")
            if bot_name and chat_id and message:
                bot = bot_registry.instances.get(bot_name) if hasattr(bot_registry, "instances") else None
                if bot and getattr(bot, "is_running", False):
                    try:
                        asyncio.create_task(bot.send_notification(chat_id, message))
                    except Exception as e:
                        logger.error(f"Failed to send notification via {bot_name}: {e}")

    @staticmethod
    def _on_listener_task_done(task: asyncio.Task) -> None:
        """Xử lý exceptions từ listener task để tránh unhandled task warnings."""
        try:
            task.result()
        except asyncio.CancelledError:
            return
        except Exception:
            logger.exception("BotEventSubscriber event listener stopped unexpectedly")

    async def shutdown(self) -> None:
        """Shutdown listener task và cleanup."""
        task = self._listener_task
        if task and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await asyncio.wait_for(asyncio.shield(task), timeout=2.0)
        self._listener_task = None
        self._pending_listener = None

    @property
    def listener_task(self) -> Optional[asyncio.Task]:
        """Trả về listener task để quản lý bên ngoài."""
        return self._listener_task

    @listener_task.setter
    def listener_task(self, task: Optional[asyncio.Task]) -> None:
        """Đặt listener task."""
        self._listener_task = task
