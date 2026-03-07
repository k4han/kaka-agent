import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock
from agent.services.scheduler import SchedulerService
from agent.services.scheduler_storage import ScheduledTask

@pytest.mark.asyncio
async def test_scheduler_execute_job_inject_messages():
    # 1. Mock Storage
    mock_storage = AsyncMock()
    fake_task = ScheduledTask(
        job_id="job_123",
        user_id="user_abc",
        interface_type="telegram",
        chat_id="chat_789",
        task="Say hello in 1 minute",
        thread_id="sched_job_123",
        schedule_type="once",
        schedule_params={"delay_minutes": 1},
        description="Test task",
        created_at="2024-01-01T00:00:00",
        is_active=True,
    )
    mock_storage.get_task.return_value = fake_task
    
    # 2. Mock AgentFacade & _agent_factory
    mock_facade = AsyncMock()
    # run_task_isolated trả về chuỗi text
    mock_facade.run_task_isolated.return_value = "Hello World!"
    # inject_exchange là async func không trả về gì
    mock_facade.inject_exchange.return_value = None
    
    mock_agent_factory = MagicMock(return_value=mock_facade)
    
    # 3. Mock EventBus
    mock_event_bus = AsyncMock()
    
    # 4. Setup SchedulerService
    scheduler_service = SchedulerService(db_path=":memory:", agent_factory=mock_agent_factory, event_bus=mock_event_bus)
    scheduler_service.storage = mock_storage
    
    # Run target method
    await scheduler_service._execute_job("job_123")
    
    # 5. Assertions
    # Kiểm tra Factory được gọi để tạo 1 facade riêng
    mock_agent_factory.assert_called_once()
    
    # Kiểm tra run_task_isolated được gọi với đúng job_thread (isolated)
    mock_facade.run_task_isolated.assert_called_once_with(
        "Say hello in 1 minute", 
        thread_id="sched_exec_job_123"
    )
    
    # Kiểm tra inject_exchange được gọi đúng vào user_thread
    mock_facade.inject_exchange.assert_called_once_with(
        human_content="[Scheduled Task] Say hello in 1 minute",
        ai_content="Hello World!",
        thread_id="user_abc", # task.user_id hoặc chat_id
        user_id="user_abc",
        interface_type="telegram",
        chat_id="chat_789"
    )
    
    # Kiểm tra EventBus.publish được gọi để gửi notification
    mock_event_bus.publish.assert_called_once()
    event = mock_event_bus.publish.call_args[0][0]
    assert event.type == "send-notification"
    assert event.data["interface_type"] == "telegram"
    assert event.data["chat_id"] == "chat_789"
    assert "Hello World!" in event.data["message"]
    
    # Kiểm tra job "once" sẽ bị inactive sau khi execute xong
    mock_storage.update_task_status.assert_called_once_with("job_123", False)
