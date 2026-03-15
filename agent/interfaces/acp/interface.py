"""ACP Interface — manages ACP connector lifecycle.

Follows the same BaseInterface contract as Telegram, Discord, etc.
Register in __main__.py:
    await registry.register("acp", ACPInterface(facade, config))

Architecture:
    IDE (Zed/JetBrains)
      │  spawn
      ▼
    interfaces/acp/proxy.py   ──HTTP──►  ACPInterface (FastAPI routes)
      │  stdio JSON-RPC                        │
                                         AgentFacade (LangGraph core)
"""

import asyncio
import ast
import json
import logging
import uuid
from collections.abc import Sequence
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, ToolMessage
from pydantic import BaseModel

from agent.interfaces.base import BaseInterface

logger = logging.getLogger(__name__)


def _extract_text_content(content) -> str:
    """Normalize LangChain message content into plain text."""
    if isinstance(content, str):
        return content

    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type") == "text":
                text_value = item.get("text")
                if isinstance(text_value, str):
                    parts.append(text_value)
        return "".join(parts)

    return str(content or "")


def _delta_text(previous_text: str, current_text: str) -> str:
    """Return incremental text if current extends previous, else full current."""
    if not current_text:
        return ""
    if current_text.startswith(previous_text):
        return current_text[len(previous_text):]
    return current_text


def _safe_json_like(value):
    """Normalize value for JSON transport without losing detail."""
    if value is None:
        return None
    if isinstance(value, (str, int, float, bool, list, dict)):
        return value
    return str(value)


def _parse_tool_output(value):
    """Best-effort parse tool output into structured JSON-like data."""
    text = _extract_text_content(value)
    if not text:
        return ""

    try:
        return json.loads(text)
    except Exception:
        pass

    # Legacy compatibility: some tools may serialize dicts via Python repr.
    try:
        parsed = ast.literal_eval(text)
        if isinstance(parsed, (dict, list, str, int, float, bool)) or parsed is None:
            return parsed
    except Exception:
        pass

    return text


def _extract_tool_calls(last_msg: AIMessage) -> list[dict]:
    """Extract tool-call metadata from AIMessage for ACP structured updates."""
    tool_calls = getattr(last_msg, "tool_calls", None) or []
    details: list[dict] = []
    for call in tool_calls:
        if not isinstance(call, dict):
            continue
        details.append(
            {
                "id": str(call.get("id") or ""),
                "name": str(call.get("name") or "tool"),
                "args": _safe_json_like(call.get("args")),
            }
        )
    return details


def _extract_tool_result(last_msg: ToolMessage, tools: Sequence[str]) -> dict:
    """Extract tool-result metadata from ToolMessage for ACP structured updates."""
    tool_name = tools[0] if tools else (getattr(last_msg, "name", None) or "tool")
    return {
        "id": str(getattr(last_msg, "tool_call_id", "") or ""),
        "name": str(tool_name),
        "output": _safe_json_like(_parse_tool_output(getattr(last_msg, "content", ""))),
    }


# ── Request / Response schemas ────────────────────────────────────────────────

class NewSessionRequest(BaseModel):
    cwd: str = "."
    proxy_session_id: str = ""


class PromptRequest(BaseModel):
    text: str


# ── Interface ─────────────────────────────────────────────────────────────────

class ACPInterface(BaseInterface):
    """
    ACP connector — bridges IDE (via proxy.py) to the agent core.

    Unlike Telegram/Discord which poll or use webhooks,
    ACP works by the IDE spawning proxy.py as a subprocess.
    This interface registers HTTP routes that proxy.py calls.

    Sessions from ACP are tracked separately so the dashboard
    can show which IDE connections are active.
    """

    def __init__(self, facade, app: FastAPI):
        """
        Args:
            facade: AgentFacade (or equivalent) — the agent core entry point.
            app: The shared FastAPI app instance to mount routes onto.
        """
        self._facade = facade
        self._app = app
        self._running = False
        self._sessions: dict[str, dict] = {}  # session_id → {cwd, ...}

    # ── BaseInterface contract ────────────────────────────────────────────────

    @property
    def is_running(self) -> bool:
        return self._running

    async def start(self) -> None:
        """Mount ACP routes onto the shared FastAPI app."""
        if self._running:
            return

        self._register_routes()
        self._running = True
        logger.info("ACP interface started — routes mounted at /acp/*")

        # Keep alive (registry expects a long-running coroutine)
        while self._running:
            await asyncio.sleep(1)

    async def stop(self) -> None:
        """Signal shutdown — active proxy connections will time out naturally."""
        self._running = False
        self._sessions.clear()
        logger.info("ACP interface stopped.")

    def health_check(self) -> dict:
        return {
            "status": "ok" if self._running else "stopped",
            "active_sessions": len(self._sessions),
        }

    # ── Route registration ────────────────────────────────────────────────────

    def _register_routes(self) -> None:
        """Add /acp/* routes to the shared FastAPI app."""

        @self._app.post("/acp/sessions")
        async def create_session(req: NewSessionRequest):
            session_id = req.proxy_session_id or f"acp_{uuid.uuid4().hex[:10]}"
            self._sessions[session_id] = {"cwd": req.cwd, "source": "acp"}
            logger.debug("ACP session created: %s  cwd=%s", session_id, req.cwd)
            return {"session_id": session_id}

        @self._app.post("/acp/sessions/{session_id}/prompt")
        async def prompt(session_id: str, req: PromptRequest):
            if session_id not in self._sessions:
                raise HTTPException(status_code=404, detail="Session not found")

            cwd = self._sessions[session_id]["cwd"]

            async def generate():
                sent_text_chunk = False
                last_final_text = ""
                try:
                    async for event in self._facade.stream_chat(
                        message=req.text,
                        thread_id=session_id,
                        cwd=cwd,
                    ):
                        messages = event.get("messages") if isinstance(event, dict) else None
                        if not messages:
                            continue

                        last_msg = messages[-1]
                        event_type, tools = self._facade.classify_stream_event(last_msg)

                        text = ""
                        if isinstance(last_msg, AIMessage):
                            full_text = _extract_text_content(last_msg.content)
                            if event_type == "final":
                                text = _delta_text(last_final_text, full_text)
                                last_final_text = full_text
                        elif isinstance(last_msg, ToolMessage):
                            tool_name = tools[0] if tools else "tool"
                            text = f"\n[{event_type}] {tool_name}\n"

                        if not text and event_type == "tool_call":
                            tool_label = ", ".join(tools) if tools else "tool"
                            text = f"\n[tool_call] {tool_label}\n"

                        if not text:
                            continue

                        sent_text_chunk = True
                        tool_calls = _extract_tool_calls(last_msg) if isinstance(last_msg, AIMessage) and event_type == "tool_call" else []
                        tool_result = _extract_tool_result(last_msg, tools) if isinstance(last_msg, ToolMessage) and event_type == "tool_result" else None
                        chunk_data = json.dumps(
                            {
                                "text": text,
                                "event_type": event_type,
                                "tools": tools,
                                "tool_calls": tool_calls,
                                "tool_result": tool_result,
                            }
                        )
                        yield f"data: {chunk_data}\n\n"

                    # Graceful degradation: always ensure at least one final text chunk.
                    if not sent_text_chunk:
                        response = await self._facade.chat(
                            message=req.text,
                            thread_id=session_id,
                            cwd=cwd,
                        )
                        chunk_data = json.dumps(
                            {"text": response, "event_type": "final", "tools": []}
                        )
                        yield f"data: {chunk_data}\n\n"
                except Exception as e:
                    logger.error("ACP prompt error [%s]: %s", session_id, e)
                    error_json = json.dumps({"text": f"Error: {e}"})
                    yield f"data: {error_json}\n\n"
                finally:
                    yield "data: [DONE]\n\n"

            return StreamingResponse(generate(), media_type="text/event-stream")

        @self._app.delete("/acp/sessions/{session_id}")
        async def close_session(session_id: str):
            self._sessions.pop(session_id, None)
            return {"deleted": session_id}

        @self._app.get("/acp/sessions")
        async def list_sessions():
            return {"sessions": [
                {"id": sid, **info}
                for sid, info in self._sessions.items()
            ]}