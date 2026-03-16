"""ACP streaming / event translation helpers.

Translates LangGraph events into ACP protocol chunks (SSE payloads).
All functions here are pure helpers with no side-effects; they do not
touch session state or FastAPI.
"""

import ast
import json
from collections.abc import Sequence

from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage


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
