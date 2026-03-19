import httpx
import pytest
from agent.services.provider import services
from fastapi import FastAPI
from httpx import ASGITransport

from agent.dashboard.app import setup_dashboard_routes
from agent.dashboard.dependencies import require_auth
from agent.services.bots.bot_manager import BotInfo, BotManager, BotStatus
from agent.services.core.config_store import ConfigStore


class _FakeBotManager:
    def __init__(self) -> None:
        self.register_calls = []

    def register(self, name: str, **kwargs) -> None:
        self.register_calls.append((name, dict(kwargs)))

    async def start(self, name: str) -> BotInfo:
        return BotInfo(name=name, status=BotStatus.RUNNING, error=None)

    def get_all_status(self):
        return {}


class _FakeConfigStore:
    def __init__(self):
        self._data = {}

    def get(self, key, default=None):
        return self._data.get(key, default)

    def set(self, key, value):
        self._data[key] = value


class _FakeRuntimeProvider:
    def get_default_facade(self):
        return "fake-facade"


@pytest.mark.asyncio
async def test_dashboard_bot_start_passes_facade_and_profile():
    from agent.services.agent_runtime import AgentRuntimeProvider

    services.reset()
    fake_manager = _FakeBotManager()
    fake_config = _FakeConfigStore()
    fake_runtime = _FakeRuntimeProvider()
    services.register(BotManager, fake_manager)
    services.register(ConfigStore, fake_config)
    services.register(AgentRuntimeProvider, fake_runtime)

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
    assert kwargs.get("facade") == "fake-facade"
    assert kwargs.get("interface_profile") is not None

    assert fake_config.get("bots.telegram.enabled") is True

    services.reset()


@pytest.mark.asyncio
async def test_dashboard_list_bots_includes_known_types():
    from agent.services.agent_runtime import AgentRuntimeProvider

    services.reset()
    fake_manager = _FakeBotManager()
    fake_config = _FakeConfigStore()
    fake_config.set("bots.telegram.token", "test-token")
    fake_runtime = _FakeRuntimeProvider()
    services.register(BotManager, fake_manager)
    services.register(ConfigStore, fake_config)
    services.register(AgentRuntimeProvider, fake_runtime)

    app = FastAPI()
    setup_dashboard_routes(app=app, working_dir=".")
    app.dependency_overrides[require_auth] = lambda: {"sub": "user-1", "username": "admin"}

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/bots")

    assert response.status_code == 200
    data = response.json()
    bot_names = [b["name"] for b in data["bots"]]
    assert "telegram" in bot_names
    assert "discord" in bot_names

    tg = next(b for b in data["bots"] if b["name"] == "telegram")
    assert tg["token_configured"] is True
    dc = next(b for b in data["bots"] if b["name"] == "discord")
    assert dc["token_configured"] is False

    services.reset()
