import asyncio

import pytest

from agent.services.bots.bot_manager import BotManager


class _DummyEventBus:
    def __init__(self) -> None:
        self.unsubscribed = False

    async def subscribe(self):
        return asyncio.Queue()

    async def unsubscribe(self, _queue):
        self.unsubscribed = True


@pytest.mark.asyncio
async def test_shutdown_cancels_listener_task() -> None:
    from unittest.mock import MagicMock

    event_bus = _DummyEventBus()
    manager = BotManager(
        config_store=MagicMock(),
        event_bus=event_bus,
        interface_registry=MagicMock(),
    )

    # Let listener task start and block on queue.get()
    await asyncio.sleep(0)
    task = manager._listener_task
    assert task is not None
    assert not task.done()

    await manager.shutdown()

    assert manager._listener_task is None
    assert event_bus.unsubscribed is True
