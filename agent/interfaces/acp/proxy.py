# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "httpx",
#   "agent-client-protocol>=0.8.0",
# ]
# ///
"""ACP Proxy — thin stdio process spawned by IDE (Zed, JetBrains).

This script contains NO agent logic.
It only translates ACP stdio JSON-RPC ↔ HTTP calls to ACPInterface.

Zed settings.json:
    {
      "agent_servers": {
        "My Agent": {
          "type": "custom",
          "command": "uv",
          "args": ["run", "interfaces/acp/proxy.py"],
          "env": { "PLATFORM_URL": "http://localhost:8000" }
        }
      }
    }

Install: uv add httpx
"""

import asyncio
import os
import sys
import uuid
import httpx

from acp import run_agent, Client, update_agent_message_text
from acp.helpers import start_tool_call, update_tool_call
from acp.schema import (
    InitializeResponse,
    NewSessionResponse,
    PromptResponse,
    Implementation,
    AgentCapabilities,
    PromptCapabilities
)

PLATFORM_URL = os.environ.get("PLATFORM_URL", "http://localhost:8000")


def _map_tool_kind(tool_name: str) -> str:
    """Best-effort mapping from internal tool name to ACP ToolKind."""
    normalized = (tool_name or "").lower()
    if "read" in normalized or "cat" in normalized:
        return "read"
    if "edit" in normalized or "write" in normalized or "apply_patch" in normalized:
        return "edit"
    if "delete" in normalized or "remove" in normalized:
        return "delete"
    if "move" in normalized or "rename" in normalized:
        return "move"
    if "search" in normalized or "grep" in normalized or "find" in normalized:
        return "search"
    if "run" in normalized or "terminal" in normalized or "exec" in normalized or "bash" in normalized:
        return "execute"
    if "fetch" in normalized or "web" in normalized or "http" in normalized:
        return "fetch"
    if "mode" in normalized:
        return "switch_mode"
    return "other"

class ACPProxy:
    def __init__(self):
        self.http_client = httpx.AsyncClient(base_url=PLATFORM_URL, timeout=120.0)
        self.client: Client | None = None
        # session_id -> tool_name -> queue(tool_call_id)
        self._pending_tool_calls: dict[str, dict[str, list[str]]] = {}

    def _remember_tool_call(self, session_id: str, tool_name: str, tool_call_id: str) -> None:
        session_tools = self._pending_tool_calls.setdefault(session_id, {})
        session_tools.setdefault(tool_name, []).append(tool_call_id)

    def _pop_tool_call(self, session_id: str, tool_name: str) -> str | None:
        session_tools = self._pending_tool_calls.get(session_id)
        if not session_tools:
            return None

        queue = session_tools.get(tool_name)
        if not queue:
            return None

        tool_call_id = queue.pop(0)
        if not queue:
            session_tools.pop(tool_name, None)
        if not session_tools:
            self._pending_tool_calls.pop(session_id, None)
        return tool_call_id

    def _take_tool_call(self, session_id: str, tool_name: str, preferred_id: str | None = None) -> str | None:
        """Take an existing tool_call_id, preferring an exact id match when available."""
        session_tools = self._pending_tool_calls.get(session_id)
        if not session_tools:
            return None

        queue = session_tools.get(tool_name)
        if not queue:
            return None

        if preferred_id:
            for idx, tool_call_id in enumerate(queue):
                if tool_call_id == preferred_id:
                    queue.pop(idx)
                    if not queue:
                        session_tools.pop(tool_name, None)
                    if not session_tools:
                        self._pending_tool_calls.pop(session_id, None)
                    return tool_call_id

        return self._pop_tool_call(session_id, tool_name)

    def on_connect(self, conn: Client) -> None:
        self.client = conn

    async def initialize(self, protocol_version: int, **kwargs) -> InitializeResponse:
        return InitializeResponse(
            protocolVersion=protocol_version,
            agentCapabilities=AgentCapabilities(
                prompts=PromptCapabilities()
            ),
            agentInfo=Implementation(
                name="kaka-agent-proxy",
                version="0.1.0"
            ),
            authMethods=[]
        )

    async def new_session(self, cwd: str, **kwargs) -> NewSessionResponse:
        try:
            r = await self.http_client.post("/acp/sessions", json={
                "cwd": cwd,
                "proxy_session_id": f"acp_{uuid.uuid4().hex[:8]}",
            })
            r.raise_for_status()
            return NewSessionResponse(sessionId=r.json()["session_id"])
        except Exception as e:
            raise RuntimeError(f"Platform unreachable: {e}")

    async def prompt(self, prompt: list, session_id: str, **kwargs) -> PromptResponse:
        # Each prompt has its own tool-call lifecycle.
        self._pending_tool_calls.pop(session_id, None)
        user_text = "".join(
            b.text for b in prompt if getattr(b, "type", None) == "text"
        )
        try:
            async with self.http_client.stream(
                "POST", f"/acp/sessions/{session_id}/prompt",
                json={"text": user_text},
                timeout=120.0,
            ) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    chunk_raw = line[6:]
                    if chunk_raw == "[DONE]":
                        break
                    
                    import json
                    try:
                        chunk_dict = json.loads(chunk_raw)
                        chunk = chunk_dict.get("text", "")
                        event_type = chunk_dict.get("event_type")
                        tools = chunk_dict.get("tools") or []
                        tool_calls = chunk_dict.get("tool_calls") or []
                        tool_result = chunk_dict.get("tool_result") or None
                    except Exception:
                        chunk = chunk_raw
                        event_type = None
                        tools = []
                        tool_calls = []
                        tool_result = None

                    if self.client and event_type == "tool_call" and (tool_calls or tools):
                        detailed_calls = tool_calls or [{"name": tool_name} for tool_name in tools]
                        for call in detailed_calls:
                            tool_name = str(call.get("name") or "tool")
                            tool_call_id = str(call.get("id") or f"{session_id}_{uuid.uuid4().hex[:8]}")
                            tool_args = call.get("args")
                            self._remember_tool_call(session_id, tool_name, tool_call_id)
                            await self.client.session_update(
                                session_id=session_id,
                                update=start_tool_call(
                                    tool_call_id=tool_call_id,
                                    title=tool_name,
                                    kind=_map_tool_kind(tool_name),
                                    status="in_progress",
                                    raw_input=tool_args,
                                ),
                            )

                        # Tool call details are sent as structured updates above.
                        chunk = ""

                    if self.client and event_type == "tool_result" and (tool_result or tools):
                        detailed_results = [tool_result] if isinstance(tool_result, dict) else []
                        if not detailed_results:
                            detailed_results = [{"name": tool_name} for tool_name in tools]

                        for result_item in detailed_results:
                            tool_name = str(result_item.get("name") or "tool")
                            result_output = result_item.get("output")
                            result_tool_call_id = str(result_item.get("id") or "")

                            existing_tool_call_id = self._take_tool_call(
                                session_id=session_id,
                                tool_name=tool_name,
                                preferred_id=result_tool_call_id or None,
                            )

                            # If result has id but no matching start, reuse pending by name first.
                            if not existing_tool_call_id and result_tool_call_id:
                                existing_tool_call_id = self._pop_tool_call(session_id, tool_name)

                            if not existing_tool_call_id and result_tool_call_id:
                                existing_tool_call_id = result_tool_call_id

                            if not existing_tool_call_id:
                                existing_tool_call_id = f"{session_id}_{uuid.uuid4().hex[:8]}"
                                await self.client.session_update(
                                    session_id=session_id,
                                    update=start_tool_call(
                                        tool_call_id=existing_tool_call_id,
                                        title=tool_name,
                                        kind=_map_tool_kind(tool_name),
                                        status="in_progress",
                                    ),
                                )
                            await self.client.session_update(
                                session_id=session_id,
                                update=update_tool_call(
                                    tool_call_id=existing_tool_call_id,
                                    status="completed",
                                    raw_output=result_output,
                                ),
                            )

                        # Tool events are now sent as structured updates above.
                        chunk = ""

                    if not chunk:
                        continue
                    
                    if self.client:
                        # SDK automatically handles JSON-RPC notifications via session_update
                        await self.client.session_update(
                            session_id=session_id,
                            update=update_agent_message_text(chunk)
                        )
            self._pending_tool_calls.pop(session_id, None)
            return PromptResponse(stopReason="end_turn")
        except Exception as e:
            self._pending_tool_calls.pop(session_id, None)
            raise RuntimeError(str(e))

async def main():
    proxy = ACPProxy()
    try:
        await run_agent(proxy)
    finally:
        await proxy.http_client.aclose()

if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    asyncio.run(main())