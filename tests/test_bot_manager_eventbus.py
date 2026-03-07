import pytest
import asyncio
from unittest.mock import MagicMock
from agent.services.bot_manager import BotManager
from agent.services.event_bus import EventBus, Event

@pytest.mark.asyncio
async def test_bot_manager_increment_message_count_via_eventbus():
    event_bus = EventBus()
    config_store = MagicMock()
    config_store.get.return_value = "fake_token"
    
    manager = BotManager(config_store=config_store, event_bus=event_bus, interface_registry=MagicMock())
    manager._KNOWN_FACTORIES["mock_bot"] = "not_exist"
    async def mock_start():
        pass
    mock_bot_instance = MagicMock()
    mock_bot_instance.start = mock_start
    manager._register_raw(
        "mock_bot", 
        lambda **kwargs: mock_bot_instance,
        token="fake",
    )
    
    # 1. Start _process_events background task (vì queue là nơi loop nhận update status để tick messages)
    bot_info = manager.get_status("mock_bot")
    assert bot_info.message_count == 0
    print("Publishing to event bus")
    
    # Ensure BotManager internal listener has time to register before publishing
    await asyncio.sleep(0.1)
    
    await event_bus.publish(Event(type="bot_message_processed", data={"bot_name": "mock_bot"}))
    
    # Wait cho task nhặt
    for _ in range(10):  # chơ 1s
        if manager.get_status("mock_bot").message_count == 1:
            break
        await asyncio.sleep(0.1)

    # 2. Assert count 
    print(f"Final Count = {manager.get_status('mock_bot').message_count}")
    assert manager.get_status("mock_bot").message_count == 1
