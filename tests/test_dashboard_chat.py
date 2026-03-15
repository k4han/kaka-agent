import json

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from agent.dashboard.app import setup_dashboard_routes
from agent.dashboard.dependencies import require_auth
from agent.dashboard.routes import chat


class _FakeDashboardFacade:
    def __init__(self):
        self.histories = {
            "dashboard:user-1": [
                HumanMessage(content="hello"),
                AIMessage(content="", tool_calls=[{"id": "call_1", "name": "web_search", "args": {"q": "hello"}}]),
                ToolMessage(content="search result", tool_call_id="call_1", name="web_search"),
                AIMessage(content="Hello admin"),
            ]
        }
        self.clear_calls = []

    async def stream_chat(self, message: str, thread_id: str, **metadata):
        yield {"messages": [AIMessage(content="", tool_calls=[{"id": "call_1", "name": "web_search", "args": {"q": message}}])]}
        yield {"messages": [ToolMessage(content="search result", tool_call_id="call_1", name="web_search")]}
        yield {"messages": [AIMessage(content="Hello")]}
        yield {"messages": [AIMessage(content="Hello admin")]}

    async def chat(self, message: str, thread_id: str, **metadata):
        return "fallback final"

    async def clear_history(self, thread_id: str):
        self.clear_calls.append(thread_id)
        self.histories[thread_id] = []
        return True

    def get_thread_history(self, thread_id: str):
        return list(self.histories.get(thread_id, []))

    @staticmethod
    def classify_stream_event(last_msg):
        from agent.core.facade import AgentFacade

        return AgentFacade.classify_stream_event(last_msg)


class _FallbackDashboardFacade(_FakeDashboardFacade):
    async def stream_chat(self, message: str, thread_id: str, **metadata):
        if False:
            yield {}


@pytest.fixture
def dashboard_app():
    app = FastAPI()
    setup_dashboard_routes(app=app, provider=None, model=None, working_dir=".")
    app.dependency_overrides[require_auth] = lambda: {"sub": "user-1", "username": "admin"}
    return app


@pytest.fixture(autouse=True)
def reset_chat_route():
    yield
    chat.configure(None)


@pytest.mark.asyncio
async def test_chat_requires_auth():
    app = FastAPI()
    setup_dashboard_routes(app=app, provider=None, model=None, working_dir=".")

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/api/chat/sessions")

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_chat_session_and_history(dashboard_app):
    chat.configure(_FakeDashboardFacade())

    transport = ASGITransport(app=dashboard_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        session_res = await client.post("/api/chat/sessions")
        history_res = await client.get("/api/chat/sessions/dashboard:user-1/history")

    assert session_res.status_code == 200
    assert session_res.json()["session_id"] == "dashboard:user-1"

    payload = history_res.json()
    assert payload["session_id"] == "dashboard:user-1"
    assert [item["type"] for item in payload["messages"]] == [
        "user",
        "tool_call",
        "tool_result",
        "assistant",
    ]


@pytest.mark.asyncio
async def test_chat_stream_emits_tool_and_final_events(dashboard_app):
    chat.configure(_FakeDashboardFacade())

    transport = ASGITransport(app=dashboard_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        async with client.stream(
            "POST",
            "/api/chat/sessions/dashboard:user-1/messages",
            json={"text": "hello"},
        ) as response:
            assert response.status_code == 200
            data_lines = [
                line
                async for line in response.aiter_lines()
                if line.startswith("data: ")
            ]

    payloads = [json.loads(line[6:]) for line in data_lines]
    assert [item["event_type"] for item in payloads] == [
        "tool_call",
        "tool_result",
        "assistant_delta",
        "assistant_delta",
        "done",
    ]
    assert payloads[0]["tool_calls"][0]["name"] == "web_search"
    assert payloads[1]["tool_result"]["name"] == "web_search"
    assert payloads[2]["text"] == "Hello"
    assert payloads[3]["text"] == " admin"


@pytest.mark.asyncio
async def test_chat_stream_falls_back_to_final_response(dashboard_app):
    chat.configure(_FallbackDashboardFacade())

    transport = ASGITransport(app=dashboard_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        async with client.stream(
            "POST",
            "/api/chat/sessions/dashboard:user-1/messages",
            json={"text": "hello"},
        ) as response:
            data_lines = [
                line
                async for line in response.aiter_lines()
                if line.startswith("data: ")
            ]

    payloads = [json.loads(line[6:]) for line in data_lines]
    assert payloads[0]["event_type"] == "final"
    assert payloads[0]["text"] == "fallback final"
    assert payloads[-1]["event_type"] == "done"


@pytest.mark.asyncio
async def test_chat_clear_history(dashboard_app):
    facade = _FakeDashboardFacade()
    chat.configure(facade)

    transport = ASGITransport(app=dashboard_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        delete_res = await client.delete("/api/chat/sessions/dashboard:user-1")
        history_res = await client.get("/api/chat/sessions/dashboard:user-1/history")

    assert delete_res.status_code == 200
    assert delete_res.json() == {"ok": True}
    assert facade.clear_calls == ["dashboard:user-1"]
    assert history_res.json()["messages"] == []
