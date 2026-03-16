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
import ast
import json
import os
import sys
import uuid

import httpx

from acp import run_agent, Client, update_agent_message_text, update_agent_thought_text
from acp.helpers import start_tool_call, tool_terminal_ref, update_tool_call
from acp.schema import (
    InitializeResponse,
    NewSessionResponse,
    PromptResponse,
    SetSessionConfigOptionResponse,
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


def _build_tool_title(tool_name: str, tool_args) -> str:
    """Build human-readable tool title for ACP UI."""
    default_title = str(tool_name or "tool")
    if _map_tool_kind(default_title) != "execute":
        return default_title
    if not isinstance(tool_args, dict):
        return default_title

    command_text = str(tool_args.get("command") or "").strip()
    if not command_text:
        return default_title

    compact = " ".join(command_text.split())
    if len(compact) > 120:
        compact = f"{compact[:117]}..."
    return f"{default_title}: {compact}"

class ACPProxy:
    def __init__(self):
        self.http_client = httpx.AsyncClient(base_url=PLATFORM_URL, timeout=120.0)
        self.client: Client | None = None
        self._client_supports_terminal: bool = False
        self._enable_client_terminal_execute: bool = (
            os.environ.get("ACP_ENABLE_CLIENT_TERMINAL_EXECUTE", "0").strip().lower()
            in {"1", "true", "yes", "on"}
        )
        # session_id -> tool_name -> queue(tool_call_id)
        self._pending_tool_calls: dict[str, dict[str, list[str]]] = {}
        # session_id -> tool_call_id -> terminal_id
        self._tool_terminals: dict[str, dict[str, str]] = {}
        # session_id -> config options state for ACP selectors
        self._session_config_options: dict[str, list[dict]] = {}

    @staticmethod
    def _normalize_raw_output(value):
        """Normalize raw_output into JSON-like object when possible."""
        if value is None:
            return None
        if isinstance(value, (dict, list, int, float, bool)):
            return value
        if not isinstance(value, str):
            return value

        text = value.strip()
        if not text:
            return ""

        try:
            return json.loads(text)
        except Exception:
            pass

        try:
            parsed = ast.literal_eval(text)
            if isinstance(parsed, (dict, list, str, int, float, bool)) or parsed is None:
                return parsed
        except Exception:
            pass

        return value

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

    def _remember_terminal(self, session_id: str, tool_call_id: str, terminal_id: str) -> None:
        self._tool_terminals.setdefault(session_id, {})[tool_call_id] = terminal_id

    def _pop_terminal(self, session_id: str, tool_call_id: str) -> str | None:
        terminals = self._tool_terminals.get(session_id)
        if not terminals:
            return None
        terminal_id = terminals.pop(tool_call_id, None)
        if not terminals:
            self._tool_terminals.pop(session_id, None)
        return terminal_id

    @staticmethod
    def _build_terminal_exec(tool_name: str, tool_args) -> tuple[str, list[str]] | None:
        """Build ACP terminal command for execute-style tools."""
        if not isinstance(tool_args, dict):
            return None
        if _map_tool_kind(tool_name) != "execute":
            return None

        command_text = str(tool_args.get("command") or "").strip()
        if not command_text:
            return None

        if sys.platform == "win32":
            return ("pwsh", ["-NoLogo", "-NoProfile", "-Command", command_text])
        return ("bash", ["-lc", command_text])

    def on_connect(self, conn: Client) -> None:
        self.client = conn

    async def initialize(self, protocol_version: int, client_capabilities=None, **kwargs) -> InitializeResponse:
        self._client_supports_terminal = bool(
            getattr(client_capabilities, "terminal", False) if client_capabilities is not None else False
        )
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
            payload = r.json()
            session_id = payload["session_id"]

            response_payload = {"sessionId": session_id}
            config_options = payload.get("config_options")
            if isinstance(config_options, list):
                response_payload["configOptions"] = config_options
                self._session_config_options[session_id] = config_options

            return NewSessionResponse(**response_payload)
        except Exception as e:
            raise RuntimeError(f"Platform unreachable: {e}")

    async def set_config_option(self, config_id: str, session_id: str, value: str, **kwargs) -> SetSessionConfigOptionResponse:
        """Forward config updates to ACP server and keep a local fallback cache."""
        normalized_value = value
        if isinstance(value, dict):
            normalized_value = value.get("value") or value.get("currentValue") or value.get("id") or ""
        normalized_value = str(normalized_value or "").strip()

        try:
            response = await self.http_client.post(
                f"/acp/sessions/{session_id}/config-options",
                json={"config_id": config_id, "value": normalized_value},
            )
            response.raise_for_status()

            payload = response.json()
            config_options = payload.get("config_options")
            if isinstance(config_options, list):
                self._session_config_options[session_id] = config_options
                return SetSessionConfigOptionResponse(configOptions=config_options)
        except Exception:
            pass

        config_options = self._session_config_options.get(session_id) or []
        next_options: list[dict] = []
        for option in config_options:
            if not isinstance(option, dict):
                continue
            copied_option = dict(option)
            if str(copied_option.get("id") or "") == config_id:
                allowed_values = {
                    str(item.get("value"))
                    for item in copied_option.get("options") or []
                    if isinstance(item, dict) and "value" in item
                }
                if normalized_value in allowed_values:
                    copied_option["currentValue"] = normalized_value
            next_options.append(copied_option)

        self._session_config_options[session_id] = next_options
        return SetSessionConfigOptionResponse(configOptions=next_options)

    async def prompt(self, prompt: list, session_id: str, **kwargs) -> PromptResponse:
        # Each prompt has its own tool-call lifecycle.
        self._pending_tool_calls.pop(session_id, None)
        self._tool_terminals.pop(session_id, None)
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
                            tool_title = _build_tool_title(tool_name, tool_args)
                            self._remember_tool_call(session_id, tool_name, tool_call_id)

                            terminal_content = None
                            can_embed_terminal = (
                                self._enable_client_terminal_execute
                                and self._client_supports_terminal
                                and _map_tool_kind(tool_name) == "execute"
                            )
                            if can_embed_terminal and hasattr(self.client, "create_terminal"):
                                try:
                                    terminal_spec = self._build_terminal_exec(tool_name, tool_args)
                                    if terminal_spec is not None:
                                        terminal_command, terminal_args = terminal_spec
                                        terminal_resp = await self.client.create_terminal(
                                            session_id=session_id,
                                            command=terminal_command,
                                            args=terminal_args,
                                        )
                                        terminal_id = str(getattr(terminal_resp, "terminal_id", "") or "")
                                        if terminal_id:
                                            self._remember_terminal(session_id, tool_call_id, terminal_id)
                                            terminal_content = [tool_terminal_ref(terminal_id)]
                                except Exception:
                                    terminal_content = None

                            await self.client.session_update(
                                session_id=session_id,
                                update=start_tool_call(
                                    tool_call_id=tool_call_id,
                                    title=tool_title,
                                    kind=_map_tool_kind(tool_name),
                                    status="in_progress",
                                    content=terminal_content,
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
                            result_output = self._normalize_raw_output(result_item.get("output"))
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

                            terminal_id = self._pop_terminal(session_id, existing_tool_call_id)
                            await self.client.session_update(
                                session_id=session_id,
                                update=update_tool_call(
                                    tool_call_id=existing_tool_call_id,
                                    status="completed",
                                    raw_output=result_output,
                                ),
                            )

                            if terminal_id and hasattr(self.client, "release_terminal"):
                                try:
                                    await self.client.release_terminal(
                                        session_id=session_id,
                                        terminal_id=terminal_id,
                                    )
                                except Exception:
                                    pass

                        # Tool events are now sent as structured updates above.
                        chunk = ""

                    if self.client and event_type == "thought":
                        await self.client.session_update(
                            session_id=session_id,
                            update=update_agent_thought_text(chunk)
                        )
                        continue

                    if not chunk:
                        continue
                    
                    if self.client:
                        # SDK automatically handles JSON-RPC notifications via session_update
                        await self.client.session_update(
                            session_id=session_id,
                            update=update_agent_message_text(chunk)
                        )
            self._pending_tool_calls.pop(session_id, None)
            self._tool_terminals.pop(session_id, None)
            return PromptResponse(stopReason="end_turn")
        except Exception as e:
            self._pending_tool_calls.pop(session_id, None)
            self._tool_terminals.pop(session_id, None)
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
