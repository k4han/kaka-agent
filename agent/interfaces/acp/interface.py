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
import logging
import uuid
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from agent.interfaces.base import BaseInterface

logger = logging.getLogger(__name__)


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
                try:
                    import json
                    # Call facade synchronously (async) to get full response
                    response = await self._facade.chat(
                        message=req.text,
                        thread_id=session_id,
                        cwd=cwd,
                    )
                    # Send entire response as one JSON-encoded chunk to preserve newlines out of bounds for SSE
                    chunk_data = json.dumps({"text": response})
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