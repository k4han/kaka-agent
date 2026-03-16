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

import ast
import asyncio
import json
import logging
import uuid
from collections.abc import Sequence
from copy import deepcopy
from typing import Any, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage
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


def _extract_message_chunk_text(event_data) -> str:
    """Extract text delta from LangGraph messages-mode payload."""
    if not isinstance(event_data, tuple) or not event_data:
        return ""

    chunk = event_data[0]
    if not isinstance(chunk, AIMessageChunk):
        return ""

    return _extract_text_content(getattr(chunk, "content", ""))


def _extract_chunk_parts(event_data) -> tuple[str, str]:
    """Extract visible text and reasoning text from LangGraph messages chunks."""
    if not isinstance(event_data, tuple) or not event_data:
        return ("", "")

    chunk = event_data[0]
    if not isinstance(chunk, AIMessageChunk):
        return ("", "")

    text_parts: list[str] = []
    thought_parts: list[str] = []
    for block in chunk.content_blocks:
        if not isinstance(block, dict):
            continue
        block_type = block.get("type")
        if block_type == "text":
            text_value = block.get("text")
            if isinstance(text_value, str):
                text_parts.append(text_value)
        elif block_type == "reasoning":
            reasoning_value = block.get("reasoning")
            if isinstance(reasoning_value, str):
                thought_parts.append(reasoning_value)
            summary = block.get("summary")
            if isinstance(summary, list):
                for item in summary:
                    if isinstance(item, dict):
                        summary_text = item.get("text")
                        if isinstance(summary_text, str):
                            thought_parts.append(summary_text)

    if text_parts or thought_parts:
        return ("".join(text_parts), "".join(thought_parts))

    return (_extract_text_content(getattr(chunk, "content", "")), "")


def _extract_reasoning_content(content_blocks) -> str:
    """Extract reasoning text from AIMessage/AIMessageChunk content blocks."""
    if not isinstance(content_blocks, list):
        return ""

    parts: list[str] = []
    for block in content_blocks:
        if not isinstance(block, dict) or block.get("type") != "reasoning":
            continue

        reasoning_value = block.get("reasoning")
        if isinstance(reasoning_value, str):
            parts.append(reasoning_value)

        summary = block.get("summary")
        if isinstance(summary, list):
            for item in summary:
                if isinstance(item, dict):
                    summary_text = item.get("text")
                    if isinstance(summary_text, str):
                        parts.append(summary_text)

    return "".join(parts)


# ── Request / Response schemas ────────────────────────────────────────────────

class NewSessionRequest(BaseModel):
    cwd: str = "."
    proxy_session_id: str = ""


class PromptRequest(BaseModel):
    text: str


class SetConfigOptionRequest(BaseModel):
    config_id: str
    value: Any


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

    def __init__(
        self,
        facade,
        app: FastAPI,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        model_options: Optional[list[str | dict]] = None,
    ):
        """
        Args:
            facade: AgentFacade (or equivalent) — the agent core entry point.
            app: The shared FastAPI app instance to mount routes onto.
            provider: Default provider used for ACP sessions.
            model: Default model used for ACP sessions.
            model_options: Optional model options shown to ACP clients.
        """
        self._facade = facade
        self._app = app
        self._running = False
        self._provider = provider
        self._default_model = model
        self._model_options = self._normalize_model_options(model_options)
        self._working_dir = getattr(facade, "working_dir", ".")
        self._sessions: dict[str, dict] = {}  # session_id → {cwd, ...}

    @staticmethod
    def _label_from_model_value(value: str) -> str:
        if "/" in value:
            return value.split("/", 1)[1]
        return value

    def _normalize_model_options(self, model_options: Optional[list[str | dict]]) -> list[dict]:
        """Normalize configured model options to ACP ConfigOptionValue objects."""
        normalized: list[dict] = []
        seen: set[str] = set()

        for item in model_options or []:
            value = ""
            name = ""
            description = None

            if isinstance(item, str):
                value = item.strip()
                name = self._label_from_model_value(value)
            elif isinstance(item, dict):
                raw_value = str(item.get("value") or "").strip()
                if not raw_value:
                    continue
                value = raw_value
                name = str(item.get("name") or "").strip() or self._label_from_model_value(value)
                raw_description = item.get("description")
                if raw_description is not None:
                    description = str(raw_description)
            else:
                continue

            if not value or value in seen:
                continue

            option = {"value": value, "name": name}
            if description:
                option["description"] = description
            normalized.append(option)
            seen.add(value)

        fallback_model = (self._default_model or "").strip()
        if fallback_model and fallback_model not in seen:
            normalized.insert(
                0,
                {
                    "value": fallback_model,
                    "name": self._label_from_model_value(fallback_model),
                    "description": "Default runtime model",
                },
            )
            seen.add(fallback_model)

        if not normalized:
            normalized.append(
                {
                    "value": "default",
                    "name": "Default",
                    "description": "Default runtime model",
                }
            )

        return normalized

    def _build_model_config_option(self, current_value: str) -> dict:
        return {
            "id": "model",
            "name": "Model",
            "description": "Model selector placeholder for ACP IDE clients.",
            "category": "model",
            "type": "select",
            "currentValue": current_value,
            "options": deepcopy(self._model_options),
        }

    @staticmethod
    def _resolve_model_option_value(
        requested_value: str,
        model_option: dict[str, Any],
    ) -> tuple[Optional[str], Optional[str]]:
        """Resolve submitted model value and return (resolved_value, error_reason)."""
        raw = str(requested_value or "").strip()
        if not raw:
            return None, "empty"

        options = [item for item in (model_option.get("options") or []) if isinstance(item, dict)]
        allowed_values = {
            str(item.get("value") or "").strip()
            for item in options
            if str(item.get("value") or "").strip()
        }
        if raw in allowed_values:
            return raw, None

        # Some ACP clients may send display name only (eg. "gpt-4.1").
        name_matches = [
            str(item.get("value") or "").strip()
            for item in options
            if str(item.get("name") or "").strip() == raw
            and str(item.get("value") or "").strip()
        ]
        if len(name_matches) == 1:
            return name_matches[0], None
        if len(name_matches) > 1:
            return None, "ambiguous"

        # Fallback: unique suffix match on provider/model value.
        suffix_matches = [value for value in allowed_values if value.endswith(f"/{raw}")]
        if len(suffix_matches) == 1:
            return suffix_matches[0], None
        if len(suffix_matches) > 1:
            return None, "ambiguous"

        return None, "unknown"

    def _refresh_model_options(self) -> None:
        """Refresh selector options from dashboard provider source when available."""
        try:
            from agent.providers.factory import get_dashboard_configured_model_catalog

            dynamic_options = get_dashboard_configured_model_catalog()
            if dynamic_options:
                self._model_options = self._normalize_model_options(dynamic_options)
                return
        except Exception:
            pass

        # Keep existing options if dynamic source is unavailable/empty.
        self._model_options = self._normalize_model_options(self._model_options)

    def _get_runtime_model_values(self) -> tuple[set[str], bool]:
        """Return (allowed model values, authoritative_source_available)."""
        try:
            from agent.providers.factory import (
                _get_config_store,
                get_dashboard_configured_model_catalog,
            )

            config_store = _get_config_store()
            providers_raw = config_store.get("agent.providers") if config_store else None
            if not isinstance(providers_raw, dict):
                raise RuntimeError("dashboard provider source unavailable")

            dynamic_options = get_dashboard_configured_model_catalog()
            allowed_values: set[str] = set()
            for item in dynamic_options:
                if not isinstance(item, dict):
                    continue
                value = str(item.get("value") or "").strip()
                if value:
                    allowed_values.add(value)
            return allowed_values, True
        except Exception:
            pass

        fallback_values = {
            str(item.get("value") or "").strip()
            for item in self._model_options
            if isinstance(item, dict) and str(item.get("value") or "").strip()
        }
        return fallback_values, False

    def _ensure_session_model_is_current(self, session_id: str) -> None:
        """Validate that selected session model still exists in runtime source."""
        session = self._sessions[session_id]
        current_model = str(session.get("model") or "").strip()
        if not current_model:
            raise HTTPException(
                status_code=409,
                detail="Session model is missing. Please re-select model from config options.",
            )

        allowed_values, authoritative = self._get_runtime_model_values()
        if authoritative and current_model not in allowed_values:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Session model is no longer available in current provider configuration. "
                    "Please re-select model from config options."
                ),
            )

        derived_provider = self._derive_provider_from_model(current_model)
        if derived_provider:
            session["provider"] = derived_provider

    @staticmethod
    def _derive_provider_from_model(model: str) -> Optional[str]:
        if not model:
            return None
        if "/" in model:
            return model.split("/", 1)[0]
        return None

    @staticmethod
    def _normalize_config_value(value: Any) -> str:
        """Normalize config option value from ACP clients to plain string."""
        if isinstance(value, str):
            return value.strip()

        if isinstance(value, dict):
            candidate = value.get("value")
            if candidate is None:
                candidate = value.get("currentValue")
            if candidate is None:
                candidate = value.get("id")
            return str(candidate or "").strip()

        return str(value or "").strip()

    def _update_session_model(self, session_id: str, value: str) -> dict:
        session = self._sessions[session_id]
        selected_model = value
        selected_provider = self._derive_provider_from_model(selected_model) or session.get("provider")

        session["model"] = selected_model
        session["provider"] = selected_provider

        return self._build_model_config_option(selected_model)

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
            self._refresh_model_options()
            session_id = req.proxy_session_id or f"acp_{uuid.uuid4().hex[:10]}"
            default_option = self._model_options[0]
            current_model = self._default_model or default_option["value"]
            self._sessions[session_id] = {
                "cwd": req.cwd,
                "source": "acp",
                "provider": self._derive_provider_from_model(current_model) or self._provider,
                "model": current_model,
            }
            logger.debug("ACP session created: %s  cwd=%s", session_id, req.cwd)
            return {
                "session_id": session_id,
                "config_options": [self._build_model_config_option(current_model)],
            }

        @self._app.post("/acp/sessions/{session_id}/config-options")
        async def set_config_option(session_id: str, req: SetConfigOptionRequest):
            if session_id not in self._sessions:
                raise HTTPException(status_code=404, detail="Session not found")

            self._refresh_model_options()
            normalized_value = self._normalize_config_value(req.value)

            config_options = [self._build_model_config_option(self._sessions[session_id].get("model") or self._default_model or "default")]

            if req.config_id == "model":
                model_option = config_options[0]
                resolved_value, error_reason = self._resolve_model_option_value(normalized_value, model_option)
                if resolved_value:
                    config_options = [self._update_session_model(session_id, resolved_value)]
                else:
                    if error_reason == "ambiguous":
                        raise HTTPException(
                            status_code=400,
                            detail=(
                                "Model value is ambiguous. "
                                "Please choose a full provider/model option value."
                            ),
                        )
                    raise HTTPException(
                        status_code=400,
                        detail="Model value is not valid for this session.",
                    )

            return {"config_options": config_options}

        @self._app.post("/acp/sessions/{session_id}/prompt")
        async def prompt(session_id: str, req: PromptRequest):
            if session_id not in self._sessions:
                raise HTTPException(status_code=404, detail="Session not found")

            self._ensure_session_model_is_current(session_id)

            cwd = self._sessions[session_id]["cwd"]
            session = self._sessions[session_id]
            runtime_provider = session.get("provider")
            runtime_model = session.get("model")

            async def generate():
                sent_text_chunk = False
                saw_token_chunk = False
                last_final_text = ""
                last_thought_text = ""
                try:
                    stream_method = getattr(self._facade, "stream_chat_acp", None)
                    if callable(stream_method):
                        event_stream = stream_method(
                            message=req.text,
                            thread_id=session_id,
                            cwd=cwd,
                            provider=runtime_provider,
                            model=runtime_model,
                        )
                    else:
                        event_stream = self._facade.stream_chat(
                            message=req.text,
                            thread_id=session_id,
                            cwd=cwd,
                            provider=runtime_provider,
                            model=runtime_model,
                        )

                    async for event in event_stream:
                        if (
                            isinstance(event, dict)
                            and event.get("mode") == "messages"
                        ):
                            text, thought = _extract_chunk_parts(event.get("data"))
                            if thought:
                                last_thought_text += thought
                                sent_text_chunk = True
                                chunk_data = json.dumps(
                                    {
                                        "text": thought,
                                        "event_type": "thought",
                                        "tools": [],
                                        "tool_calls": [],
                                        "tool_result": None,
                                    }
                                )
                                yield f"data: {chunk_data}\n\n"
                            if not text:
                                continue

                            saw_token_chunk = True
                            sent_text_chunk = True
                            chunk_data = json.dumps(
                                {
                                    "text": text,
                                    "event_type": "final",
                                    "tools": [],
                                    "tool_calls": [],
                                    "tool_result": None,
                                }
                            )
                            yield f"data: {chunk_data}\n\n"
                            continue

                        if (
                            isinstance(event, dict)
                            and event.get("mode") == "values"
                        ):
                            event = event.get("data")

                        if not isinstance(event, dict):
                            continue

                        messages = event.get("messages")
                        if not messages:
                            continue

                        last_msg = messages[-1]
                        event_type, tools = self._facade.classify_stream_event(last_msg)

                        text = ""
                        thought = ""
                        if isinstance(last_msg, AIMessage):
                            full_text = _extract_text_content(last_msg.content)
                            full_thought = _extract_reasoning_content(last_msg.content_blocks)
                            if event_type == "final" and not saw_token_chunk:
                                text = _delta_text(last_final_text, full_text)
                            thought = _delta_text(last_thought_text, full_thought)
                            last_final_text = full_text
                            last_thought_text = full_thought
                        elif isinstance(last_msg, ToolMessage):
                            tool_name = tools[0] if tools else "tool"
                            text = f"\n[{event_type}] {tool_name}\n"

                        if thought:
                            sent_text_chunk = True
                            chunk_data = json.dumps(
                                {
                                    "text": thought,
                                    "event_type": "thought",
                                    "tools": [],
                                    "tool_calls": [],
                                    "tool_result": None,
                                }
                            )
                            yield f"data: {chunk_data}\n\n"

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
                            provider=runtime_provider,
                            model=runtime_model,
                        )
                        chunk_data = json.dumps(
                            {"text": response, "event_type": "final", "tools": []}
                        )
                        yield f"data: {chunk_data}\n\n"
                except Exception as e:
                    logger.error("ACP prompt error [%s]: %s", session_id, e)
                    error_json = json.dumps(
                        {
                            "text": f"Error: {e}",
                            "event_type": "error",
                            "tools": [],
                            "tool_calls": [],
                            "tool_result": None,
                        }
                    )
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
