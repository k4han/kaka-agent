import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport

import agent.dashboard.routes.providers as provider_routes
from agent.dashboard.app import setup_dashboard_routes
from agent.dashboard.dependencies import require_auth
from agent.services.config_store import ConfigStore
from agent.services.registry import ServiceRegistry
from agent.services.secret_store import SecretStore


@pytest.fixture
def dashboard_app(tmp_path):
    ServiceRegistry.reset()

    config_store = ConfigStore(config_dir=str(tmp_path / "config"))
    secret_store = SecretStore(db_path=str(tmp_path / "data" / "secrets.db"))
    config_store.set_secret_store(secret_store)

    ServiceRegistry.register(ConfigStore, config_store)
    ServiceRegistry.register(SecretStore, secret_store)

    app = FastAPI()
    setup_dashboard_routes(app=app, provider=None, model=None, working_dir=".")
    app.dependency_overrides[require_auth] = lambda: {"sub": "user-1", "username": "admin"}

    yield app, config_store, secret_store

    ServiceRegistry.reset()


@pytest.mark.asyncio
async def test_create_builtin_provider_and_persist_secret(dashboard_app):
    app, _, secret_store = dashboard_app

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        create_res = await client.post(
            "/api/providers",
            json={
                "type": "builtin",
                "builtin_key": "zai",
                "api_key": "zai_test_key",
                "enabled": True,
            },
        )
        list_res = await client.get("/api/providers")

    assert create_res.status_code == 200
    payload = create_res.json()
    assert payload["provider_id"] == "zai"
    assert payload["provider"]["api_key_configured"] is True

    assert list_res.status_code == 200
    providers = list_res.json()["providers"]
    assert any(item["provider_id"] == "zai" for item in providers)
    assert secret_store.get("agent.providers.zai.api_key") == "zai_test_key"


@pytest.mark.asyncio
async def test_create_openai_compatible_provider_updates_model_options(dashboard_app):
    app, _, _ = dashboard_app

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        create_res = await client.post(
            "/api/providers",
            json={
                "type": "openai_compatible",
                "provider_id": "my-gateway",
                "display_name": "My Gateway",
                "base_url": "https://example.com/v1",
                "api_key": "sk-test-123",
                "models": ["gpt-4.1", "gpt-4.1-mini"],
                "enabled": True,
            },
        )
        model_options_res = await client.get("/api/config/models/options")

    assert create_res.status_code == 200
    assert model_options_res.status_code == 200

    options = model_options_res.json()["options"]
    values = [item["value"] for item in options]
    assert "my-gateway/gpt-4.1" in values
    assert "my-gateway/gpt-4.1-mini" in values
    assert "google/gemini-2.5-flash" not in values
    assert "zai/glm-4.7-flash" not in values


@pytest.mark.asyncio
async def test_update_and_delete_provider(dashboard_app):
    app, _, secret_store = dashboard_app

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        create_res = await client.post(
            "/api/providers",
            json={
                "type": "openai_compatible",
                "provider_id": "gateway-a",
                "base_url": "https://example.com/v1",
                "api_key": "sk-initial",
                "models": ["model-a"],
                "enabled": True,
            },
        )
        assert create_res.status_code == 200

        update_res = await client.put(
            "/api/providers/gateway-a",
            json={
                "display_name": "Gateway A",
                "models": ["model-b", "model-c"],
                "enabled": False,
            },
        )
        assert update_res.status_code == 200

        list_res = await client.get("/api/providers")
        assert list_res.status_code == 200
        provider = next(item for item in list_res.json()["providers"] if item["provider_id"] == "gateway-a")
        assert provider["display_name"] == "Gateway A"
        assert provider["enabled"] is False
        assert provider["models"] == ["model-b", "model-c"]

        delete_res = await client.delete("/api/providers/gateway-a")
        assert delete_res.status_code == 200

    assert secret_store.get("agent.providers.gateway-a.api_key") is None


@pytest.mark.asyncio
async def test_create_provider_rejects_duplicate_ids(dashboard_app):
    app, _, _ = dashboard_app

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        first_openai = await client.post(
            "/api/providers",
            json={
                "type": "openai_compatible",
                "provider_id": "my-gateway",
                "base_url": "https://example.com/v1",
                "api_key": "sk-first",
                "models": ["model-a"],
                "enabled": True,
            },
        )
        second_openai = await client.post(
            "/api/providers",
            json={
                "type": "openai_compatible",
                "provider_id": "my-gateway",
                "base_url": "https://example.com/v1",
                "api_key": "sk-second",
                "models": ["model-b"],
                "enabled": True,
            },
        )

        first_builtin = await client.post(
            "/api/providers",
            json={
                "type": "builtin",
                "builtin_key": "zai",
                "api_key": "zai-key",
                "enabled": True,
            },
        )
        second_builtin = await client.post(
            "/api/providers",
            json={
                "type": "builtin",
                "builtin_key": "zai",
                "api_key": "zai-key-2",
                "enabled": True,
            },
        )

    assert first_openai.status_code == 200
    assert second_openai.status_code == 409
    assert first_builtin.status_code == 200
    assert second_builtin.status_code == 409


@pytest.mark.asyncio
async def test_create_openai_compatible_without_api_key_does_not_persist_provider(dashboard_app):
    app, config_store, _ = dashboard_app

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        create_res = await client.post(
            "/api/providers",
            json={
                "type": "openai_compatible",
                "provider_id": "no-key-gateway",
                "base_url": "https://example.com/v1",
                "models": ["model-a"],
                "enabled": True,
            },
        )

    assert create_res.status_code == 400
    provider_map = config_store.get("agent.providers") or {}
    assert "no-key-gateway" not in provider_map


@pytest.mark.asyncio
async def test_create_builtin_runtime_unsupported_provider_is_rejected(dashboard_app):
    app, _, _ = dashboard_app

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        create_res = await client.post(
            "/api/providers",
            json={
                "type": "builtin",
                "builtin_key": "openrouter",
                "api_key": "or-key",
                "enabled": True,
            },
        )

    assert create_res.status_code == 400
    assert "not supported at runtime" in create_res.json().get("detail", "")


@pytest.mark.asyncio
async def test_legacy_model_catalog_update_endpoint_is_disabled(dashboard_app):
    app, _, _ = dashboard_app

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/config/models",
            json={"models": [{"value": "zai/glm-4.7-flash"}]},
        )

    assert response.status_code == 400
    assert "managed via /api/providers" in response.json().get("detail", "")


@pytest.mark.asyncio
async def test_provider_crud_invalidates_llm_cache(dashboard_app, monkeypatch):
    app, _, _ = dashboard_app
    calls = {"count": 0}

    def _fake_clear_cache():
        calls["count"] += 1

    monkeypatch.setattr(provider_routes, "clear_llm_cache", _fake_clear_cache)

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        create_res = await client.post(
            "/api/providers",
            json={
                "type": "openai_compatible",
                "provider_id": "cache-test-gateway",
                "base_url": "https://example.com/v1",
                "api_key": "sk-test",
                "models": ["model-a"],
                "enabled": True,
            },
        )
        assert create_res.status_code == 200

        update_res = await client.put(
            "/api/providers/cache-test-gateway",
            json={
                "models": ["model-b"],
            },
        )
        assert update_res.status_code == 200

        delete_res = await client.delete("/api/providers/cache-test-gateway")
        assert delete_res.status_code == 200

    assert calls["count"] == 3
