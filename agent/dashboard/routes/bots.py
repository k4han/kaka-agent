"""Bot management routes — start, stop, restart, status."""

from fastapi import APIRouter, HTTPException

from agent.services.bot_manager import BotManager, BotStatus
from agent.services.registry import ServiceRegistry

from ..schemas import BotActionResponse

router = APIRouter(tags=["bots"])

# Context values set by create_dashboard_app() when including router
_provider = None
_model = None
_working_dir = None


def configure(provider=None, model=None, working_dir=None):
    """Configure bot route context (called from app factory)."""
    global _provider, _model, _working_dir
    _provider = provider
    _model = model
    _working_dir = working_dir


@router.get("")
async def list_bots():
    """List all registered bots and their status."""
    bot_manager = ServiceRegistry.get(BotManager)
    bots = bot_manager.get_all_status()
    return {
        "bots": [info.to_dict() for info in bots.values()]
    }


@router.get("/{name}")
async def get_bot_status(name: str):
    """Get status of a specific bot."""
    bot_manager = ServiceRegistry.get(BotManager)
    info = bot_manager.get_status(name)
    if not info:
        raise HTTPException(status_code=404, detail=f"Bot '{name}' not found")
    return info.to_dict()


@router.post("/{name}/start", response_model=BotActionResponse)
async def start_bot(name: str):
    """Start a registered bot."""
    bot_manager = ServiceRegistry.get(BotManager)

    try:
        # Ensure bot is registered (BotManager handles factory selection + token lookup)
        bot_manager.register(
            name,
            provider=_provider,
            model=_model,
            working_dir=_working_dir,
        )

        info = await bot_manager.start(name)
        return BotActionResponse(
            name=name,
            status=info.status.value,
            error=info.error,
            message=f"Bot '{name}' started successfully" if info.status == BotStatus.RUNNING else "Failed to start bot"
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/{name}/stop", response_model=BotActionResponse)
async def stop_bot(name: str):
    """Stop a running bot."""
    bot_manager = ServiceRegistry.get(BotManager)
    try:
        info = await bot_manager.stop(name)
        return BotActionResponse(
            name=name,
            status=info.status.value,
            error=info.error,
            message=f"Bot '{name}' stopped"
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{name}/restart", response_model=BotActionResponse)
async def restart_bot(name: str):
    """Restart a bot."""
    bot_manager = ServiceRegistry.get(BotManager)
    try:
        info = await bot_manager.restart(name)
        return BotActionResponse(
            name=name,
            status=info.status.value,
            error=info.error,
            message=f"Bot '{name}' restarted"
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
