import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport

from agent.dashboard.app import setup_dashboard_routes
from agent.dashboard.dependencies import require_auth
from agent.services.bot_manager import BotInfo, BotManager, BotStatus
from agent.services.registry import ServiceRegistry


class _FakeBotManager:
    def __init__(self) -> None:
        self.register_calls = []

    def register(self, name: str, **kwargs) -> None:
        self.register_calls.append((name, dict(kwargs)))

    async def start(self, name: str) -> BotInfo:
        return BotInfo(name=name, status=BotStatus.RUNNING, error=None)


@pytest.mark.asyncio
async def test_dashboard_bot_start_does_not_pass_provider_model_snapshot():
    ServiceRegistry.reset()
    fake_manager = _FakeBotManager()
    ServiceRegistry.register(BotManager, fake_manager)

    app = FastAPI()
    setup_dashboard_routes(
        app=app,
        provider="legacy-provider",
        model="legacy-provider/legacy-model",
        working_dir=".",
    )
    app.dependency_overrides[require_auth] = lambda: {"sub": "user-1", "username": "admin"}

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/api/bots/telegram/start")

    assert response.status_code == 200
    assert len(fake_manager.register_calls) == 1

    _, kwargs = fake_manager.register_calls[0]
    assert kwargs.get("working_dir") == "."
    assert "provider" not in kwargs
    assert "model" not in kwargs

    ServiceRegistry.reset()
