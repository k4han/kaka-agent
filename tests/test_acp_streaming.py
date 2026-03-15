import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport
from langchain_core.messages import AIMessage, ToolMessage

from agent.interfaces.acp.interface import ACPInterface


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
    assert len(collector.updates) == 3
    assert all(sid == "test_session" for sid, _ in collector.updates)

    update_kinds = [getattr(update, "session_update", None) for _, update in collector.updates]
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
