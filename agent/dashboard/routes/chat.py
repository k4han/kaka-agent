"""Dashboard chat routes — admin-only web chat with SSE streaming."""

import ast
import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse, JSONResponse
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from ..dependencies import require_auth
from ..schemas import ChatMessageRequest

logger = logging.getLogger(__name__)

router = APIRouter(tags=["chat"])

_facade = None
_interface_profile = None


def configure(facade, interface_profile: dict | None = None) -> None:
    """Configure shared facade instance for dashboard chat."""
    global _facade, _interface_profile
    _facade = facade
    _interface_profile = interface_profile


def _require_facade():
    if _facade is None:
        raise RuntimeError("Dashboard chat facade is not configured")
    return _facade


def _canonical_session_id(auth_data: dict) -> str:
    user_id = auth_data.get("sub")
    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid auth session")
    return f"dashboard:{user_id}"


def _extract_text_content(content: Any) -> str:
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
    if not current_text:
        return ""
    if current_text.startswith(previous_text):
        return current_text[len(previous_text):]
    return current_text


def _safe_json_like(value: Any):
    if value is None:
        return None
    if isinstance(value, (str, int, float, bool, list, dict)):
        return value
    return str(value)


def _parse_tool_output(value: Any):
    text = _extract_text_content(value)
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

    return text


def _extract_tool_calls(last_msg: AIMessage) -> list[dict]:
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


def _extract_tool_result(last_msg: ToolMessage, tools: list[str]) -> dict:
    tool_name = tools[0] if tools else (getattr(last_msg, "name", None) or "tool")
    return {
        "id": str(getattr(last_msg, "tool_call_id", "") or ""),
        "name": str(tool_name),
        "output": _safe_json_like(_parse_tool_output(getattr(last_msg, "content", ""))),
    }


def _normalize_history_message(message) -> dict | None:
    if isinstance(message, HumanMessage):
        return {
            "type": "user",
            "text": _extract_text_content(message.content),
        }

    if isinstance(message, ToolMessage):
        tool_name = getattr(message, "name", None) or "tool"
        return {
            "type": "tool_result",
            "text": f"[tool_result] {tool_name}",
            "tool_result": _extract_tool_result(message, [tool_name]),
        }

    if isinstance(message, AIMessage):
        if getattr(message, "tool_calls", None):
            tool_calls = _extract_tool_calls(message)
            return {
                "type": "tool_call",
                "text": f"[tool_call] {', '.join(call['name'] for call in tool_calls) or 'tool'}",
                "tool_calls": tool_calls,
            }
        return {
            "type": "assistant",
            "text": _extract_text_content(message.content),
        }

    return None


@router.post("/sessions")
async def ensure_chat_session(auth_data: dict = Depends(require_auth)):
    """Return canonical chat session for current admin."""
    return {"session_id": _canonical_session_id(auth_data)}


@router.get("/sessions/{session_id}/history")
async def get_chat_history(session_id: str, auth_data: dict = Depends(require_auth)):
    """Return normalized history for the current admin session."""
    canonical = _canonical_session_id(auth_data)
    if session_id != canonical:
        raise HTTPException(status_code=403, detail="Forbidden session")

    facade = _require_facade()
    messages = []
    for item in facade.get_thread_history(canonical):
        normalized = _normalize_history_message(item)
        if normalized is not None and normalized.get("text"):
            messages.append(normalized)

    return {"session_id": canonical, "messages": messages}


@router.delete("/sessions/{session_id}")
async def clear_chat_session(session_id: str, auth_data: dict = Depends(require_auth)):
    """Clear canonical chat history for current admin."""
    canonical = _canonical_session_id(auth_data)
    if session_id != canonical:
        raise HTTPException(status_code=403, detail="Forbidden session")

    facade = _require_facade()
    ok = await facade.clear_history(canonical)
    return {"ok": ok}


@router.post("/sessions/{session_id}/messages")
async def stream_chat_message(
    session_id: str,
    request: ChatMessageRequest,
    auth_data: dict = Depends(require_auth),
    stream: bool = Query(True, description="Use SSE streaming"),
):
    """Stream dashboard chat response over SSE or return JSON response."""
    canonical = _canonical_session_id(auth_data)
    if session_id != canonical:
        raise HTTPException(status_code=403, detail="Forbidden session")

    message_text = request.text.strip()
    if not message_text:
        raise HTTPException(status_code=400, detail="Message text is required")

    facade = _require_facade()

    # Non-streaming mode: return JSON directly
    if not stream:
        try:
            response = await facade.chat(
                message=message_text,
                thread_id=canonical,
                interface_profile=_interface_profile,
            )
            return JSONResponse(content={
                "text": response or "Không có phản hồi từ AI",
                "content": response or "",
            })
        except Exception as exc:
            logger.error(f"Chat error: {exc}", exc_info=True)
            return JSONResponse(
                content={"text": f"Lỗi: {str(exc)}", "content": ""},
                status_code=500
            )

    # Streaming mode: use SSE
    async def generate():
        sent_text_chunk = False
        last_final_text = ""
        received_events = 0
        try:
            async for event in facade.stream_chat(
                message=message_text,
                thread_id=canonical,
                interface_profile=_interface_profile,
            ):
                received_events += 1
                logger.debug(f"Stream event #{received_events}: {type(event)} - {event.keys() if isinstance(event, dict) else 'N/A'}")
                
                if not isinstance(event, dict):
                    logger.warning(f"Event is not a dict: {type(event)}")
                    continue

                messages = event.get("messages")
                if not messages:
                    logger.warning(f"Event has no messages: {event.keys()}")
                    continue

                last_msg = messages[-1]
                event_type, tools = facade.classify_stream_event(last_msg)
                payload = {
                    "text": "",
                    "event_type": event_type,
                    "tools": tools,
                    "tool_calls": [],
                    "tool_result": None,
                }

                if isinstance(last_msg, AIMessage):
                    if event_type == "tool_call":
                        payload["tool_calls"] = _extract_tool_calls(last_msg)
                        payload["text"] = f"[tool_call] {', '.join(tools) or 'tool'}"
                        yield f"data: {json.dumps(payload)}\n\n"
                    elif event_type == "final":
                        current_text = _extract_text_content(last_msg.content)
                        text_delta = _delta_text(last_final_text, current_text)
                        last_final_text = current_text
                        if text_delta:
                            payload["event_type"] = "assistant_delta"
                            payload["text"] = text_delta
                            sent_text_chunk = True
                            yield f"data: {json.dumps(payload)}\n\n"
                    # Skip unknown event types silently
                elif isinstance(last_msg, ToolMessage):
                    payload["event_type"] = "tool_result"
                    payload["tool_result"] = _extract_tool_result(last_msg, tools)
                    payload["text"] = f"[tool_result] {payload['tool_result']['name']}"
                    yield f"data: {json.dumps(payload)}\n\n"

            logger.info(f"Stream completed: received {received_events} events, sent_text_chunk={sent_text_chunk}")
            
            # Fallback: nếu không có chunk nào được gửi, gọi chat thông thường
            if not sent_text_chunk:
                try:
                    logger.info("Using fallback chat() method")
                    response = await facade.chat(
                        message=message_text,
                        thread_id=canonical,
                        interface_profile=_interface_profile,
                    )
                    logger.info(f"Fallback response: {response[:100] if response else 'None'}...")
                    yield f"data: {json.dumps({'text': response or 'Không có phản hồi từ AI', 'event_type': 'final', 'tools': [], 'tool_calls': [], 'tool_result': None})}\n\n"
                except Exception as fallback_error:
                    logger.error(f"Chat fallback failed: {fallback_error}")
                    yield f"data: {json.dumps({'text': f'Lỗi: {str(fallback_error)}', 'event_type': 'error', 'tools': [], 'tool_calls': [], 'tool_result': None})}\n\n"

            yield f"data: {json.dumps({'text': '', 'event_type': 'done', 'tools': [], 'tool_calls': [], 'tool_result': None})}\n\n"
        except Exception as exc:
            logger.error(f"Stream chat error: {exc}", exc_info=True)
            yield f"data: {json.dumps({'text': f'Error: {str(exc)}', 'event_type': 'error', 'tools': [], 'tool_calls': [], 'tool_result': None})}\n\n"
            yield f"data: {json.dumps({'text': '', 'event_type': 'done', 'tools': [], 'tool_calls': [], 'tool_result': None})}\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream")
