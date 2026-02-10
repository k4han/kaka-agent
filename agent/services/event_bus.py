"""EventBus — In-memory pub/sub cho dashboard SSE events.

Kiến trúc đơn giản: các service (BotManager, Scheduler) publish events,
SSE endpoint subscribe và stream tới browser clients.
"""

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class Event:
    """Một event trong hệ thống."""

    type: str  # "bot-status", "schedule-update", "config-change", "log"
    data: dict = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_sse(self) -> str:
        """Format thành SSE message."""
        import json

        return f"event: {self.type}\ndata: {json.dumps(self.data)}\n\n"


class EventBus:
    """In-memory pub/sub event bus.

    - Producers gọi publish(event) để broadcast
    - Consumers gọi subscribe() để nhận asyncio.Queue
    - Mỗi SSE connection = 1 subscriber
    """

    def __init__(self):
        self._subscribers: list[asyncio.Queue[Event]] = []
        self._lock = asyncio.Lock()

    async def publish(self, event: Event) -> None:
        """Broadcast event tới tất cả subscribers."""
        async with self._lock:
            dead: list[asyncio.Queue] = []
            for queue in self._subscribers:
                try:
                    queue.put_nowait(event)
                except asyncio.QueueFull:
                    dead.append(queue)
            # Cleanup subscribers bị full (client disconnect / quá chậm)
            for q in dead:
                self._subscribers.remove(q)

    async def subscribe(self) -> asyncio.Queue[Event]:
        """Đăng ký nhận events. Trả về Queue để consumer await."""
        queue: asyncio.Queue[Event] = asyncio.Queue(maxsize=100)
        async with self._lock:
            self._subscribers.append(queue)
        return queue

    async def unsubscribe(self, queue: asyncio.Queue[Event]) -> None:
        """Hủy đăng ký subscriber."""
        async with self._lock:
            try:
                self._subscribers.remove(queue)
            except ValueError:
                pass

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)


# ── Singleton ────────────────────────────────────────────────

_event_bus: Optional[EventBus] = None


def get_event_bus() -> EventBus:
    """Lấy singleton EventBus instance."""
    global _event_bus
    if _event_bus is None:
        _event_bus = EventBus()
    return _event_bus
