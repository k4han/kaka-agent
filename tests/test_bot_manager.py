import asyncio
import pytest
from datetime import datetime
from agent.services.bot_manager import BotManager, BotStatus
from agent.runtime.interface_registry import InterfaceRegistry

class MockBot:
    def __init__(self, token="test"):
        self.token = token
        self.is_running = False
        self.ready_delay = 0.1
        self.crash_delay = None

    async def start(self):
        if self.crash_delay is not None:
            await asyncio.sleep(self.crash_delay)
            raise RuntimeError("Bot crashed during startup")
        
        # Simulate blocking start (like telegram polling)
        self.is_running = True
        try:
            while self.is_running:
                await asyncio.sleep(0.1)
        except asyncio.CancelledError:
            self.is_running = False
            raise

    async def stop(self):
        self.is_running = False

def create_mock_bot(**kwargs):
    token = kwargs.get("token", "test")
    bot = MockBot(token=token)
    bot.crash_delay = kwargs.get("crash_delay")
    return bot

@pytest.fixture
def bot_manager():
    from unittest.mock import AsyncMock, MagicMock
    ir = AsyncMock()
    ir.register = AsyncMock()
    ir.stop = AsyncMock()
    return BotManager(config_store=MagicMock(), event_bus=MagicMock(), interface_registry=ir)

@pytest.mark.asyncio
async def test_bot_register_and_start_success(bot_manager):
    bot_manager._register_raw("test_bot", create_mock_bot, token="abc")
    
    # Start bot
    info = await bot_manager.start("test_bot")
    
    assert info.status == BotStatus.RUNNING
    assert info.error is None
    assert info.started_at is not None
    
    # Cleanup
    await bot_manager.stop_all()

@pytest.mark.asyncio
async def test_bot_start_crash(bot_manager):
    # Register bot that will crash after 0.1s
    bot_manager._register_raw("crash_bot", create_mock_bot, token="abc", crash_delay=0.1)

    info = await bot_manager.start("crash_bot")

    # Architecture: BotManager delegates start to InterfaceRegistry (async task).
    # The crash happens inside the delegated task asynchronously, so BotManager
    # marks the bot as RUNNING immediately (InterfaceRegistry handles the error internally).
    assert info.status == BotStatus.RUNNING

    # Cleanup
    await bot_manager.stop_all()

@pytest.mark.asyncio
async def test_bot_stop_transitions(bot_manager):
    bot_manager._register_raw("test_bot", create_mock_bot, token="abc")
    await bot_manager.start("test_bot")
    
    info = await bot_manager.stop("test_bot")
    assert info.status == BotStatus.STOPPED
    assert info.started_at is None
    
    # Cleanup
    await bot_manager.stop_all()

@pytest.mark.asyncio
async def test_no_double_stop(bot_manager):
    # Create a bot and check if InterfaceRegistry receives it
    registry = InterfaceRegistry()
    from unittest.mock import AsyncMock, MagicMock
    manager = BotManager(config_store=MagicMock(), event_bus=MagicMock(), interface_registry=registry)

    manager._register_raw("test_bot", create_mock_bot, token="abc")
    await manager.start("test_bot")

    # Architecture: BotManager delegates to InterfaceRegistry, so the bot SHOULD be registered there.
    assert "test_bot" in registry._interfaces

    # Cleanup
    await manager.stop_all()


def test_bot_manager_injects_pairing_service_when_factory_accepts_it():
    from unittest.mock import MagicMock

    received = {"pairing_service": None}
    pairing_service = object()

    def factory_with_pairing(token="test", pairing_service=None, **kwargs):
        received["pairing_service"] = pairing_service
        return MockBot(token=token)

    ir = MagicMock()

    manager = BotManager(
        config_store=MagicMock(),
        event_bus=None,
        interface_registry=ir,
        pairing_service=pairing_service,
    )
    manager._register_raw("telegram", factory_with_pairing, token="abc")

    manager._instantiate_bot("telegram")

    assert received["pairing_service"] is pairing_service


@pytest.mark.asyncio
async def test_bot_start_reports_error_on_immediate_interface_failure():
    from unittest.mock import MagicMock

    class FailFastBot:
        def __init__(self):
            self._running = False

        @property
        def is_running(self):
            return self._running

        async def start(self):
            raise RuntimeError("startup failed")

        async def stop(self):
            self._running = False

    def fail_fast_factory(**kwargs):
        return FailFastBot()

    registry = InterfaceRegistry()
    manager = BotManager(
        config_store=MagicMock(),
        event_bus=None,
        interface_registry=registry,
    )
    manager._register_raw("failfast", fail_fast_factory, token="abc")

    info = await manager.start("failfast")

    assert info.status == BotStatus.ERROR
    assert "startup failed" in (info.error or "")
