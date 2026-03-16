import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage

from agent.interfaces.acp.interface import ACPInterface
from agent.services.config_store import ConfigStore
from agent.services.registry import ServiceRegistry
from agent.services.secret_store import SecretStore


def _load_proxy_module():
    proxy_path = (
        Path(__file__).resolve().parents[1]
        / "agent"
        / "interfaces"
        / "acp"
        / "proxy.py"
    )
    spec = importlib.util.spec_from_file_location("acp_proxy_module", proxy_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _FakeFacadeStream:
    async def stream_chat(self, message: str, thread_id: str, **metadata):
        yield {
            "messages": [
                AIMessage(content="", tool_calls=[{"name": "web_search", "args": {}, "id": "1"}])
            ]
        }
        yield {
            "messages": [
                ToolMessage(content="search result", tool_call_id="1", name="web_search")
            ]
        }
        yield {"messages": [AIMessage(content="Hello")]}
        yield {"messages": [AIMessage(content="Hello world")]}

    async def chat(self, message: str, thread_id: str, **metadata):
        return "Hello world"

    @staticmethod
    def classify_stream_event(last_msg):
        from agent.core.facade import AgentFacade

        return AgentFacade.classify_stream_event(last_msg)


class _FakeFacadeFallback:
    async def stream_chat(self, message: str, thread_id: str, **metadata):
        if False:
            yield {}

    async def chat(self, message: str, thread_id: str, **metadata):
        return "fallback final"

    @staticmethod
    def classify_stream_event(last_msg):
        from agent.core.facade import AgentFacade

        return AgentFacade.classify_stream_event(last_msg)


class _FakeRuntimeModelFacade(_FakeFacadeFallback):
    def __init__(self):
        self.calls = []

    async def stream_chat(self, message: str, thread_id: str, **metadata):
        self.calls.append(metadata)
        yield {"messages": [AIMessage(content=f"model={metadata.get('model')}")]}

    async def chat(self, message: str, thread_id: str, **metadata):
        self.calls.append(metadata)
        return f"model={metadata.get('model')}"


class _FakeFacadeACPStream:
    async def stream_chat_acp(self, message: str, thread_id: str, **metadata):
        yield {
            "mode": "values",
            "data": {
                "messages": [
                    AIMessage(content="", tool_calls=[{"name": "web_search", "args": {}, "id": "1"}])
                ]
            },
        }
        yield {
            "mode": "values",
            "data": {
                "messages": [
                    ToolMessage(content="search result", tool_call_id="1", name="web_search")
                ]
            },
        }
        yield {
            "mode": "messages",
            "data": (
                AIMessageChunk(
                    content_blocks=[
                        {"type": "reasoning", "reasoning": "Need to inspect files."},
                        {"type": "text", "text": "Hello"},
                    ]
                ),
                {"langgraph_node": "llm_call"},
            ),
        }
        yield {
            "mode": "messages",
            "data": (
                AIMessageChunk(
                    content_blocks=[
                        {"type": "reasoning", "reasoning": "Found the issue."},
                        {"type": "text", "text": " world"},
                    ]
                ),
                {"langgraph_node": "llm_call"},
            ),
        }
        yield {
            "mode": "values",
            "data": {
                "messages": [
                    AIMessage(
                        content_blocks=[
                            {"type": "reasoning", "reasoning": "Need to inspect files.Found the issue."},
                            {"type": "text", "text": "Hello world"},
                        ]
                    )
                ]
            },
        }

    async def chat(self, message: str, thread_id: str, **metadata):
        return "Hello world"

    @staticmethod
    def classify_stream_event(last_msg):
        from agent.core.facade import AgentFacade

        return AgentFacade.classify_stream_event(last_msg)


class _FakeFacadeRaisingStream:
    async def stream_chat(self, message: str, thread_id: str, **metadata):
        raise RuntimeError("boom")
        if False:
            yield {}

    async def chat(self, message: str, thread_id: str, **metadata):
        return "unused"

    @staticmethod
    def classify_stream_event(last_msg):
        from agent.core.facade import AgentFacade

        return AgentFacade.classify_stream_event(last_msg)


@pytest.mark.asyncio
async def test_acp_prompt_streams_multiple_chunks_with_tool_events():
    app = FastAPI()
    interface = ACPInterface(facade=_FakeFacadeStream(), app=app)
    interface._register_routes()

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        create = await client.post(
            "/acp/sessions", json={"cwd": ".", "proxy_session_id": "acp_test_1"}
        )
        assert create.status_code == 200

        async with client.stream(
            "POST", "/acp/sessions/acp_test_1/prompt", json={"text": "hi"}
        ) as response:
            assert response.status_code == 200
            data_lines = [
                line
                async for line in response.aiter_lines()
                if line.startswith("data: ")
            ]

    assert len(data_lines) >= 4

    payloads = []
    for line in data_lines:
        raw = line[6:]
        if raw == "[DONE]":
            continue
        payloads.append(raw)

    assert payloads
    decoded = [json.loads(item) for item in payloads]

    assert any(item.get("event_type") == "tool_call" for item in decoded)
    assert any(item.get("event_type") == "tool_result" for item in decoded)
    assert any(item.get("text") == "Hello" for item in decoded)
    assert any(item.get("text") == " world" for item in decoded)


@pytest.mark.asyncio
async def test_acp_prompt_prefers_token_chunks_when_facade_supports_acp_stream():
    app = FastAPI()
    interface = ACPInterface(facade=_FakeFacadeACPStream(), app=app)
    interface._register_routes()

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        create = await client.post(
            "/acp/sessions", json={"cwd": ".", "proxy_session_id": "acp_test_tokens"}
        )
        assert create.status_code == 200

        async with client.stream(
            "POST", "/acp/sessions/acp_test_tokens/prompt", json={"text": "hi"}
        ) as response:
            assert response.status_code == 200
            data_lines = [
                line
                async for line in response.aiter_lines()
                if line.startswith("data: ")
            ]

    payloads = []
    for line in data_lines:
        raw = line[6:]
        if raw == "[DONE]":
            continue
        payloads.append(json.loads(raw))

    final_texts = [item.get("text") for item in payloads if item.get("event_type") == "final"]
    thought_texts = [item.get("text") for item in payloads if item.get("event_type") == "thought"]
    assert final_texts == ["Hello", " world"]
    assert thought_texts == ["Need to inspect files.", "Found the issue."]
    assert any(item.get("event_type") == "tool_call" for item in payloads)
    assert any(item.get("event_type") == "tool_result" for item in payloads)


@pytest.mark.asyncio
async def test_acp_prompt_stream_fallback_to_final_chat():
    app = FastAPI()
    interface = ACPInterface(facade=_FakeFacadeFallback(), app=app)
    interface._register_routes()

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        await client.post(
            "/acp/sessions", json={"cwd": ".", "proxy_session_id": "acp_test_2"}
        )

        async with client.stream(
            "POST", "/acp/sessions/acp_test_2/prompt", json={"text": "hi"}
        ) as response:
            lines = [
                line
                async for line in response.aiter_lines()
                if line.startswith("data: ")
            ]

    payloads = []
    for line in lines:
        raw = line[6:]
        if raw == "[DONE]":
            continue
        payloads.append(json.loads(raw))

    assert payloads[-1]["text"] == "fallback final"
    assert payloads[-1]["event_type"] == "final"


@pytest.mark.asyncio
async def test_acp_create_session_returns_model_config_options():
    app = FastAPI()
    interface = ACPInterface(
        facade=_FakeFacadeFallback(),
        app=app,
        provider="zai",
        model="zai/glm-4.7-flash",
        model_options=["zai/glm-4.7-flash", "zai/glm-4.5-flash"],
    )
    interface._register_routes()

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        create = await client.post(
            "/acp/sessions", json={"cwd": ".", "proxy_session_id": "acp_picker_1"}
        )

    assert create.status_code == 200
    payload = create.json()
    assert payload["session_id"] == "acp_picker_1"

    config_options = payload["config_options"]
    assert len(config_options) == 1
    model_option = config_options[0]
    assert model_option["id"] == "model"
    assert model_option["category"] == "model"
    assert model_option["type"] == "select"
    assert model_option["currentValue"] == "zai/glm-4.7-flash"
    assert [item["value"] for item in model_option["options"]] == [
        "zai/glm-4.7-flash",
        "zai/glm-4.5-flash",
    ]


@pytest.mark.asyncio
async def test_acp_set_config_option_updates_session_model_and_uses_runtime_model():
    app = FastAPI()
    facade = _FakeRuntimeModelFacade()

    interface = ACPInterface(
        facade=facade,
        app=app,
        provider="zai",
        model="zai/glm-4.7-flash",
        model_options=["zai/glm-4.7-flash", "zai/glm-4.5-flash"],
    )
    interface._register_routes()

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        create = await client.post(
            "/acp/sessions", json={"cwd": ".", "proxy_session_id": "acp_switch_1"}
        )
        assert create.status_code == 200

        set_config = await client.post(
            "/acp/sessions/acp_switch_1/config-options",
            json={"config_id": "model", "value": "zai/glm-4.5-flash"},
        )
        assert set_config.status_code == 200
        payload = set_config.json()
        assert payload["config_options"][0]["currentValue"] == "zai/glm-4.5-flash"

        async with client.stream(
            "POST", "/acp/sessions/acp_switch_1/prompt", json={"text": "hi"}
        ) as response:
            lines = [
                line
                async for line in response.aiter_lines()
                if line.startswith("data: ")
            ]

    decoded = []
    for line in lines:
        raw = line[6:]
        if raw == "[DONE]":
            continue
        decoded.append(json.loads(raw))

    assert any(item.get("text") == "model=zai/glm-4.5-flash" for item in decoded)
    assert facade.calls
    assert facade.calls[-1]["model"] == "zai/glm-4.5-flash"
    assert facade.calls[-1]["provider"] == "zai"


@pytest.mark.asyncio
async def test_acp_set_config_option_accepts_dict_value_and_updates_runtime_model():
    app = FastAPI()
    facade = _FakeRuntimeModelFacade()

    interface = ACPInterface(
        facade=facade,
        app=app,
        provider="zai",
        model="zai/glm-4.7-flash",
        model_options=["zai/glm-4.7-flash", "zai/glm-4.5-flash"],
    )
    interface._register_routes()

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        create = await client.post(
            "/acp/sessions", json={"cwd": ".", "proxy_session_id": "acp_switch_dict_1"}
        )
        assert create.status_code == 200

        set_config = await client.post(
            "/acp/sessions/acp_switch_dict_1/config-options",
            json={"config_id": "model", "value": {"value": "zai/glm-4.5-flash"}},
        )
        assert set_config.status_code == 200
        payload = set_config.json()
        assert payload["config_options"][0]["currentValue"] == "zai/glm-4.5-flash"

        async with client.stream(
            "POST", "/acp/sessions/acp_switch_dict_1/prompt", json={"text": "hi"}
        ) as response:
            lines = [
                line
                async for line in response.aiter_lines()
                if line.startswith("data: ")
            ]

    decoded = []
    for line in lines:
        raw = line[6:]
        if raw == "[DONE]":
            continue
        decoded.append(json.loads(raw))

    assert any(item.get("text") == "model=zai/glm-4.5-flash" for item in decoded)
    assert facade.calls
    assert facade.calls[-1]["model"] == "zai/glm-4.5-flash"


@pytest.mark.asyncio
async def test_acp_set_config_option_accepts_short_model_name_and_switches_provider():
    app = FastAPI()
    facade = _FakeRuntimeModelFacade()

    interface = ACPInterface(
        facade=facade,
        app=app,
        provider="zai",
        model="zai/glm-4.7-flash",
        model_options=["zai/glm-4.7-flash", "my-gateway/gpt-4.1"],
    )
    interface._register_routes()

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        create = await client.post(
            "/acp/sessions", json={"cwd": ".", "proxy_session_id": "acp_switch_short_name_1"}
        )
        assert create.status_code == 200

        set_config = await client.post(
            "/acp/sessions/acp_switch_short_name_1/config-options",
            json={"config_id": "model", "value": "gpt-4.1"},
        )
        assert set_config.status_code == 200
        payload = set_config.json()
        assert payload["config_options"][0]["currentValue"] == "my-gateway/gpt-4.1"

        async with client.stream(
            "POST", "/acp/sessions/acp_switch_short_name_1/prompt", json={"text": "hi"}
        ) as response:
            lines = [
                line
                async for line in response.aiter_lines()
                if line.startswith("data: ")
            ]

    decoded = []
    for line in lines:
        raw = line[6:]
        if raw == "[DONE]":
            continue
        decoded.append(json.loads(raw))

    assert any(item.get("text") == "model=my-gateway/gpt-4.1" for item in decoded)
    assert facade.calls
    assert facade.calls[-1]["provider"] == "my-gateway"
    assert facade.calls[-1]["model"] == "my-gateway/gpt-4.1"


@pytest.mark.asyncio
async def test_acp_set_config_option_rejects_unknown_model_value():
    app = FastAPI()
    interface = ACPInterface(
        facade=_FakeFacadeFallback(),
        app=app,
        provider="zai",
        model="zai/glm-4.7-flash",
        model_options=["zai/glm-4.7-flash"],
    )
    interface._register_routes()

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        create = await client.post(
            "/acp/sessions", json={"cwd": ".", "proxy_session_id": "acp_unknown_model_1"}
        )
        assert create.status_code == 200

        set_config = await client.post(
            "/acp/sessions/acp_unknown_model_1/config-options",
            json={"config_id": "model", "value": "does-not-exist"},
        )

    assert set_config.status_code == 400
    assert "not valid" in set_config.json()["detail"]


@pytest.mark.asyncio
async def test_acp_set_config_option_rejects_ambiguous_short_model_name():
    app = FastAPI()
    interface = ACPInterface(
        facade=_FakeFacadeFallback(),
        app=app,
        provider="zai",
        model="zai/glm-4.7-flash",
        model_options=["gateway-a/gpt-4.1", "gateway-b/gpt-4.1"],
    )
    interface._register_routes()

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        create = await client.post(
            "/acp/sessions", json={"cwd": ".", "proxy_session_id": "acp_ambiguous_model_1"}
        )
        assert create.status_code == 200

        set_config = await client.post(
            "/acp/sessions/acp_ambiguous_model_1/config-options",
            json={"config_id": "model", "value": "gpt-4.1"},
        )

    assert set_config.status_code == 400
    assert "ambiguous" in set_config.json()["detail"]


@pytest.mark.asyncio
async def test_acp_prompt_stream_emits_structured_error_event():
    app = FastAPI()
    interface = ACPInterface(facade=_FakeFacadeRaisingStream(), app=app)
    interface._register_routes()

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        create = await client.post(
            "/acp/sessions", json={"cwd": ".", "proxy_session_id": "acp_error_event_1"}
        )
        assert create.status_code == 200

        async with client.stream(
            "POST", "/acp/sessions/acp_error_event_1/prompt", json={"text": "hi"}
        ) as response:
            lines = [
                line
                async for line in response.aiter_lines()
                if line.startswith("data: ")
            ]

    decoded = []
    for line in lines:
        raw = line[6:]
        if raw == "[DONE]":
            continue
        decoded.append(json.loads(raw))

    assert decoded
    assert decoded[-1]["event_type"] == "error"
    assert "boom" in decoded[-1]["text"]
    assert decoded[-1]["tool_calls"] == []
    assert decoded[-1]["tool_result"] is None


@pytest.mark.asyncio
async def test_acp_new_session_refreshes_model_options_from_provider_db(tmp_path):
    ServiceRegistry.reset()

    config_store = ConfigStore(config_dir=str(tmp_path / "config"))
    secret_store = SecretStore(db_path=str(tmp_path / "data" / "secrets.db"))
    config_store.set_secret_store(secret_store)

    ServiceRegistry.register(ConfigStore, config_store)
    ServiceRegistry.register(SecretStore, secret_store)

    # Initial provider in DB.
    config_store.set(
        "agent.providers",
        {
            "zai": {
                "type": "builtin",
                "provider_id": "zai",
                "builtin_key": "zai",
                "enabled": True,
                "models": ["glm-4.7-flash"],
            }
        },
    )
    config_store.set("agent.providers.zai.api_key", "zai-key")

    app = FastAPI()
    interface = ACPInterface(
        facade=_FakeFacadeFallback(),
        app=app,
        provider="zai",
        model="zai/glm-4.7-flash",
        model_options=["zai/glm-4.7-flash"],
    )
    interface._register_routes()

    # Add new provider after ACP interface has already started.
    config_store.set(
        "agent.providers.my-gateway",
        {
            "type": "openai_compatible",
            "provider_id": "my-gateway",
            "enabled": True,
            "models": ["gpt-4.1"],
            "base_url": "https://example.com/v1",
        },
    )
    config_store.set("agent.providers.my-gateway.api_key", "gw-key")

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        create = await client.post(
            "/acp/sessions", json={"cwd": ".", "proxy_session_id": "acp_dynamic_models_1"}
        )

    assert create.status_code == 200
    model_option = create.json()["config_options"][0]
    values = [item["value"] for item in model_option["options"]]
    assert "zai/glm-4.7-flash" in values
    assert "my-gateway/gpt-4.1" in values

    ServiceRegistry.reset()


@pytest.mark.asyncio
async def test_acp_prompt_rejects_stale_model_when_provider_removed_from_db(tmp_path):
    ServiceRegistry.reset()

    config_store = ConfigStore(config_dir=str(tmp_path / "config"))
    secret_store = SecretStore(db_path=str(tmp_path / "data" / "secrets.db"))
    config_store.set_secret_store(secret_store)

    ServiceRegistry.register(ConfigStore, config_store)
    ServiceRegistry.register(SecretStore, secret_store)

    config_store.set(
        "agent.providers",
        {
            "zai": {
                "type": "builtin",
                "provider_id": "zai",
                "builtin_key": "zai",
                "enabled": True,
                "models": ["glm-4.7-flash"],
            }
        },
    )
    config_store.set("agent.providers.zai.api_key", "zai-key")

    app = FastAPI()
    interface = ACPInterface(
        facade=_FakeFacadeFallback(),
        app=app,
        provider="zai",
        model="zai/glm-4.7-flash",
        model_options=["zai/glm-4.7-flash"],
    )
    interface._register_routes()

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        create = await client.post(
            "/acp/sessions", json={"cwd": ".", "proxy_session_id": "acp_stale_removed_1"}
        )
        assert create.status_code == 200

        config_store.set("agent.providers", {})

        prompt = await client.post(
            "/acp/sessions/acp_stale_removed_1/prompt",
            json={"text": "hi"},
        )

    assert prompt.status_code == 409
    assert "no longer available" in prompt.json()["detail"]
    ServiceRegistry.reset()


@pytest.mark.asyncio
async def test_acp_prompt_rejects_stale_model_when_provider_disabled(tmp_path):
    ServiceRegistry.reset()

    config_store = ConfigStore(config_dir=str(tmp_path / "config"))
    secret_store = SecretStore(db_path=str(tmp_path / "data" / "secrets.db"))
    config_store.set_secret_store(secret_store)

    ServiceRegistry.register(ConfigStore, config_store)
    ServiceRegistry.register(SecretStore, secret_store)

    config_store.set(
        "agent.providers",
        {
            "zai": {
                "type": "builtin",
                "provider_id": "zai",
                "builtin_key": "zai",
                "enabled": True,
                "models": ["glm-4.7-flash"],
            }
        },
    )
    config_store.set("agent.providers.zai.api_key", "zai-key")

    app = FastAPI()
    interface = ACPInterface(
        facade=_FakeFacadeFallback(),
        app=app,
        provider="zai",
        model="zai/glm-4.7-flash",
        model_options=["zai/glm-4.7-flash"],
    )
    interface._register_routes()

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        create = await client.post(
            "/acp/sessions", json={"cwd": ".", "proxy_session_id": "acp_stale_disabled_1"}
        )
        assert create.status_code == 200

        config_store.set(
            "agent.providers.zai",
            {
                "type": "builtin",
                "provider_id": "zai",
                "builtin_key": "zai",
                "enabled": False,
                "models": ["glm-4.7-flash"],
            },
        )

        prompt = await client.post(
            "/acp/sessions/acp_stale_disabled_1/prompt",
            json={"text": "hi"},
        )

    assert prompt.status_code == 409
    assert "no longer available" in prompt.json()["detail"]
    ServiceRegistry.reset()


class _SessionCollector:
    def __init__(self):
        self.updates = []
        self.terminals_created = []
        self.terminals_released = []

    async def session_update(self, session_id: str, update):
        self.updates.append((session_id, update))

    async def create_terminal(self, command: str, session_id: str, args=None, cwd=None, env=None, output_byte_limit=None, **kwargs):
        self.terminals_created.append(
            {
                "session_id": session_id,
                "command": command,
                "args": args or [],
                "cwd": cwd,
            }
        )
        return SimpleNamespace(terminal_id="term_test_1")

    async def release_terminal(self, session_id: str, terminal_id: str, **kwargs):
        self.terminals_released.append({"session_id": session_id, "terminal_id": terminal_id})
        return None


@pytest.mark.asyncio
async def test_acp_proxy_parses_enriched_and_legacy_payloads():
    proxy_module = _load_proxy_module()
    ACPProxy = proxy_module.ACPProxy

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/acp/sessions/test_session/prompt":
            body = (
                'data: {"text":"thinking...","event_type":"thought","tools":[]}\n\n'
                'data: {"text":"[tool_call] read_file","event_type":"tool_call","tools":["read_file"],"tool_calls":[{"id":"tc_read_1","name":"read_file","args":{"path":"D:\\\\CODE_C\\\\agent-build"}}]}\n\n'
                'data: {"text":"[tool_result] read_file","event_type":"tool_result","tools":["read_file"],"tool_result":{"id":"tc_read_1","name":"read_file","output":"file content here"}}\n\n'
                "data: plain legacy line\\n\\n\n\n"
                "data: [DONE]\n\n"
            )
            return httpx.Response(
                200,
                text=body,
                headers={"content-type": "text/event-stream"},
            )
        return httpx.Response(404, text="not found")

    transport = httpx.MockTransport(handler)
    proxy = ACPProxy()
    await proxy.http_client.aclose()
    proxy.http_client = httpx.AsyncClient(base_url="http://test", transport=transport)

    collector = _SessionCollector()
    proxy.client = collector

    class _Block:
        type = "text"

        def __init__(self, text: str):
            self.text = text

    result = await proxy.prompt([_Block("hello")], session_id="test_session")

    assert result.stopReason == "end_turn"
    assert len(collector.updates) == 4
    assert all(sid == "test_session" for sid, _ in collector.updates)

    update_kinds = [getattr(update, "session_update", None) for _, update in collector.updates]
    assert "agent_thought_chunk" in update_kinds
    assert "tool_call" in update_kinds
    assert "tool_call_update" in update_kinds
    assert "agent_message_chunk" in update_kinds

    start_update = next(update for _, update in collector.updates if getattr(update, "session_update", None) == "tool_call")
    progress_update = next(update for _, update in collector.updates if getattr(update, "session_update", None) == "tool_call_update")
    assert getattr(start_update, "kind", None) == "read"
    assert getattr(start_update, "raw_input", None) == {"path": "D:\\CODE_C\\agent-build"}
    assert getattr(progress_update, "raw_output", None) == "file content here"

    await proxy.http_client.aclose()


@pytest.mark.asyncio
async def test_acp_proxy_links_tool_lifecycle_when_result_id_differs():
    proxy_module = _load_proxy_module()
    ACPProxy = proxy_module.ACPProxy

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/acp/sessions/test_session/prompt":
            body = (
                'data: {"text":"[tool_call] ls","event_type":"tool_call","tools":["ls"],"tool_calls":[{"id":"","name":"ls","args":{"path":"D:\\\\CODE_C"}}]}\n\n'
                'data: {"text":"[tool_result] ls","event_type":"tool_result","tools":["ls"],"tool_result":{"id":"remote_result_id","name":"ls","output":"ok"}}\n\n'
                "data: [DONE]\n\n"
            )
            return httpx.Response(
                200,
                text=body,
                headers={"content-type": "text/event-stream"},
            )
        return httpx.Response(404, text="not found")

    transport = httpx.MockTransport(handler)
    proxy = ACPProxy()
    await proxy.http_client.aclose()
    proxy.http_client = httpx.AsyncClient(base_url="http://test", transport=transport)

    collector = _SessionCollector()
    proxy.client = collector

    class _Block:
        type = "text"

        def __init__(self, text: str):
            self.text = text

    result = await proxy.prompt([_Block("hello")], session_id="test_session")

    assert result.stopReason == "end_turn"
    updates = [update for _, update in collector.updates]
    tool_start = next(update for update in updates if getattr(update, "session_update", None) == "tool_call")
    tool_done = next(update for update in updates if getattr(update, "session_update", None) == "tool_call_update")
    assert tool_start.tool_call_id == tool_done.tool_call_id
    assert tool_start.title == "ls"
    assert tool_done.raw_output == "ok"

    await proxy.http_client.aclose()


@pytest.mark.asyncio
async def test_acp_proxy_normalizes_structured_raw_output():
    proxy_module = _load_proxy_module()
    ACPProxy = proxy_module.ACPProxy

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/acp/sessions/test_session/prompt":
            body = (
                'data: {"text":"[tool_call] bash","event_type":"tool_call","tools":["bash"],"tool_calls":[{"id":"tc_bash_1","name":"bash","args":{"command":"pwd"}}]}\n\n'
                'data: {"text":"[tool_result] bash","event_type":"tool_result","tools":["bash"],"tool_result":{"id":"tc_bash_1","name":"bash","output":"{\\"session_id\\": \\"default\\", \\"output\\": \\"ok\\", \\"stderr\\": \\"\\", \\"status\\": \\"completed\\"}"}}\n\n'
                "data: [DONE]\n\n"
            )
            return httpx.Response(
                200,
                text=body,
                headers={"content-type": "text/event-stream"},
            )
        return httpx.Response(404, text="not found")

    transport = httpx.MockTransport(handler)
    proxy = ACPProxy()
    await proxy.http_client.aclose()
    proxy.http_client = httpx.AsyncClient(base_url="http://test", transport=transport)

    collector = _SessionCollector()
    proxy.client = collector

    class _Block:
        type = "text"

        def __init__(self, text: str):
            self.text = text

    result = await proxy.prompt([_Block("hello")], session_id="test_session")

    assert result.stopReason == "end_turn"
    updates = [update for _, update in collector.updates]
    tool_done = next(update for update in updates if getattr(update, "session_update", None) == "tool_call_update")
    assert isinstance(tool_done.raw_output, dict)
    assert tool_done.raw_output["status"] == "completed"
    assert tool_done.raw_output["output"] == "ok"

    await proxy.http_client.aclose()


@pytest.mark.asyncio
async def test_acp_proxy_initialize_caches_terminal_capability():
    proxy_module = _load_proxy_module()
    ACPProxy = proxy_module.ACPProxy

    proxy = ACPProxy()
    response = await proxy.initialize(protocol_version=1, client_capabilities=SimpleNamespace(terminal=True))

    assert response.protocolVersion == 1
    assert proxy._client_supports_terminal is True

    await proxy.http_client.aclose()


@pytest.mark.asyncio
async def test_acp_proxy_new_session_preserves_model_config_options():
    proxy_module = _load_proxy_module()
    ACPProxy = proxy_module.ACPProxy

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/acp/sessions":
            return httpx.Response(
                200,
                json={
                    "session_id": "acp_picker_proxy_1",
                    "config_options": [
                        {
                            "id": "model",
                            "name": "Model",
                            "category": "model",
                            "type": "select",
                            "currentValue": "zai/glm-4.7-flash",
                            "options": [
                                {"value": "zai/glm-4.7-flash", "name": "glm-4.7-flash"},
                                {"value": "zai/glm-4.5-flash", "name": "glm-4.5-flash"},
                            ],
                        }
                    ],
                },
            )
        return httpx.Response(404, text="not found")

    proxy = ACPProxy()
    await proxy.http_client.aclose()
    proxy.http_client = httpx.AsyncClient(base_url="http://test", transport=httpx.MockTransport(handler))

    response = await proxy.new_session(cwd=".")

    assert response.session_id == "acp_picker_proxy_1"
    assert response.config_options is not None
    assert len(response.config_options) == 1
    model_option = response.config_options[0].root
    assert model_option.id == "model"
    assert model_option.current_value == "zai/glm-4.7-flash"

    await proxy.http_client.aclose()


@pytest.mark.asyncio
async def test_acp_proxy_set_config_option_updates_selector_state_only():
    proxy_module = _load_proxy_module()
    ACPProxy = proxy_module.ACPProxy

    proxy = ACPProxy()
    session_id = "acp_picker_proxy_2"
    proxy._session_config_options[session_id] = [
        {
            "id": "model",
            "name": "Model",
            "category": "model",
            "type": "select",
            "currentValue": "zai/glm-4.7-flash",
            "options": [
                {"value": "zai/glm-4.7-flash", "name": "glm-4.7-flash"},
                {"value": "zai/glm-4.5-flash", "name": "glm-4.5-flash"},
            ],
        }
    ]

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/acp/sessions/{session_id}/config-options":
            payload = json.loads(request.content.decode("utf-8"))
            assert payload == {"config_id": "model", "value": "zai/glm-4.5-flash"}
            return httpx.Response(
                200,
                json={
                    "config_options": [
                        {
                            "id": "model",
                            "name": "Model",
                            "category": "model",
                            "type": "select",
                            "currentValue": "zai/glm-4.5-flash",
                            "options": [
                                {"value": "zai/glm-4.7-flash", "name": "glm-4.7-flash"},
                                {"value": "zai/glm-4.5-flash", "name": "glm-4.5-flash"},
                            ],
                        }
                    ]
                },
            )
        return httpx.Response(404, text="not found")

    await proxy.http_client.aclose()
    proxy.http_client = httpx.AsyncClient(base_url="http://test", transport=httpx.MockTransport(handler))

    response = await proxy.set_config_option(
        config_id="model",
        session_id=session_id,
        value="zai/glm-4.5-flash",
    )

    assert response.config_options is not None
    assert len(response.config_options) == 1
    model_option = response.config_options[0].root
    assert model_option.current_value == "zai/glm-4.5-flash"

    await proxy.http_client.aclose()


@pytest.mark.asyncio
async def test_acp_proxy_embeds_terminal_content_for_bash_when_enabled(monkeypatch):
    proxy_module = _load_proxy_module()
    ACPProxy = proxy_module.ACPProxy

    monkeypatch.setenv("ACP_ENABLE_CLIENT_TERMINAL_EXECUTE", "1")

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/acp/sessions/test_session/prompt":
            body = (
                'data: {"text":"[tool_call] bash","event_type":"tool_call","tools":["bash"],"tool_calls":[{"id":"tc_exec_1","name":"bash","args":{"command":"echo hi"}}]}\n\n'
                'data: {"text":"[tool_result] bash","event_type":"tool_result","tools":["bash"],"tool_result":{"id":"tc_exec_1","name":"bash","output":{"status":"completed","output":"hi"}}}\n\n'
                "data: [DONE]\n\n"
            )
            return httpx.Response(
                200,
                text=body,
                headers={"content-type": "text/event-stream"},
            )
        return httpx.Response(404, text="not found")

    transport = httpx.MockTransport(handler)
    proxy = ACPProxy()
    await proxy.http_client.aclose()
    proxy.http_client = httpx.AsyncClient(base_url="http://test", transport=transport)
    await proxy.initialize(protocol_version=1, client_capabilities=SimpleNamespace(terminal=True))

    collector = _SessionCollector()
    proxy.client = collector

    class _Block:
        type = "text"

        def __init__(self, text: str):
            self.text = text

    result = await proxy.prompt([_Block("hello")], session_id="test_session")

    assert result.stopReason == "end_turn"
    assert collector.terminals_created
    assert collector.terminals_created[0]["command"] in {"pwsh", "bash"}
    assert collector.terminals_released == [{"session_id": "test_session", "terminal_id": "term_test_1"}]

    updates = [update for _, update in collector.updates]
    start_update = next(update for update in updates if getattr(update, "session_update", None) == "tool_call")
    assert start_update.title == "bash: echo hi"
    assert start_update.content is not None
    assert len(start_update.content) == 1
    assert getattr(start_update.content[0], "type", None) == "terminal"
    assert getattr(start_update.content[0], "terminal_id", None) == "term_test_1"

    await proxy.http_client.aclose()
