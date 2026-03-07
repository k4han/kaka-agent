"""SSE events route — Server-Sent Events for real-time dashboard updates."""

import asyncio

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from agent.services.event_bus import EventBus
from agent.services.registry import ServiceRegistry

router = APIRouter(tags=["events"])


@router.get("")
async def sse_events():
    """SSE endpoint — streams real-time events to dashboard clients."""
    event_bus = ServiceRegistry.get(EventBus)
    queue = await event_bus.subscribe()

    async def event_generator():
        try:
            # Send initial heartbeat
            yield "event: connected\ndata: {}\n\n"
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=30.0)
                    yield event.to_sse()
                except asyncio.TimeoutError:
                    # Send keepalive ping every 30s
                    yield ": keepalive\n\n"
        except asyncio.CancelledError:
            pass
        finally:
            await event_bus.unsubscribe(queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
