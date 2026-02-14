"""Channel pairing routes — pair/unpair users via codes."""

from fastapi import APIRouter, HTTPException

from agent.services.event_bus import Event, get_event_bus
from agent.services.pairing import get_pairing_service

router = APIRouter(tags=["pairing"])


@router.post("/{channel}/generate")
async def generate_pair_code(channel: str):
    """Generate a 6-digit pair code for a channel."""
    if channel not in ("telegram", "discord"):
        raise HTTPException(status_code=400, detail=f"Unknown channel: {channel}")

    pairing = get_pairing_service()
    result = pairing.generate_code(channel)

    event_bus = get_event_bus()
    await event_bus.publish(Event(
        type="audit",
        data={"action": "pair_code_generated", "channel": channel},
    ))

    return result


@router.get("/{channel}/users")
async def get_paired_users(channel: str):
    """Get list of paired users for a channel."""
    if channel not in ("telegram", "discord"):
        raise HTTPException(status_code=400, detail=f"Unknown channel: {channel}")

    pairing = get_pairing_service()
    users = pairing.get_paired_users(channel)
    return {"channel": channel, "users": users}


@router.delete("/{channel}/{chat_id}")
async def unpair_user(channel: str, chat_id: str):
    """Remove pairing for a user."""
    if channel not in ("telegram", "discord"):
        raise HTTPException(status_code=400, detail=f"Unknown channel: {channel}")

    pairing = get_pairing_service()
    removed = pairing.unpair(channel, chat_id)
    if not removed:
        raise HTTPException(
            status_code=404,
            detail=f"User {chat_id} not paired on {channel}",
        )

    event_bus = get_event_bus()
    await event_bus.publish(Event(
        type="audit",
        data={
            "action": "user_unpaired",
            "channel": channel,
            "chat_id": chat_id,
        },
    ))

    return {"ok": True, "channel": channel, "chat_id": chat_id}


@router.get("/{channel}/code")
async def get_active_pair_code(channel: str):
    """Get the currently active pair code for a channel (if any)."""
    if channel not in ("telegram", "discord"):
        raise HTTPException(status_code=400, detail=f"Unknown channel: {channel}")

    pairing = get_pairing_service()
    active = pairing.get_active_code(channel)
    return {"channel": channel, "active_code": active}
