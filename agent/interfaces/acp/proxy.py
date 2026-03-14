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
from acp.schema import (
    InitializeResponse,
    NewSessionResponse,
    PromptResponse,
    Implementation,
    AgentCapabilities,
    PromptCapabilities
)

PLATFORM_URL = os.environ.get("PLATFORM_URL", "http://localhost:8000")

class ACPProxy:
    def __init__(self):
        self.http_client = httpx.AsyncClient(base_url=PLATFORM_URL, timeout=120.0)
        self.client: Client | None = None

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
                    except Exception:
                        chunk = chunk_raw
                    
                    if self.client:
                        # SDK automatically handles JSON-RPC notifications via session_update
                        await self.client.session_update(
                            session_id=session_id,
                            update=update_agent_message_text(chunk)
                        )
            return PromptResponse(stopReason="end_turn")
        except Exception as e:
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