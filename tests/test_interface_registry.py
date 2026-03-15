import asyncio

import pytest

from agent.interfaces.base import BaseInterface
from agent.runtime.interface_registry import InterfaceRegistry


class NonRunningButBlockingInterface(BaseInterface):
    """Interface that never flips is_running=True but blocks in start()."""

    def __init__(self) -> None:
        self._running = False
        self.stop_called = False

    @property
    def is_running(self) -> bool:
        return self._running

    async def start(self) -> None:
        while True:
            await asyncio.sleep(1)

    async def stop(self) -> None:
        self.stop_called = True


@pytest.mark.asyncio
async def test_stop_cleans_task_when_not_running_flag() -> None:
    registry = InterfaceRegistry()
    interface = NonRunningButBlockingInterface()

    await registry.register("ghost", interface, auto_start=True)
    await asyncio.sleep(0)

    assert "ghost" in registry._tasks

    await registry.stop("ghost")

    assert interface.stop_called is True
    assert "ghost" not in registry._tasks
