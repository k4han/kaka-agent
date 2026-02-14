"""Bot management routes — start, stop, restart, status."""

from typing import Optional

from fastapi import APIRouter, HTTPException

from agent.services.bot_manager import BotStatus, get_bot_manager
from agent.services.config_store import get_config_store

from ..schemas import BotActionResponse

router = APIRouter(tags=["bots"])

# These will be set by create_dashboard_app() when including router
_provider: Optional[str] = None
_model: Optional[str] = None
_working_dir: Optional[str] = None


def configure(provider: Optional[str], model: Optional[str], working_dir: Optional[str]):
    """Configure bot route context (called from app factory)."""
    global _provider, _model, _working_dir
    _provider = provider
    _model = model
    _working_dir = working_dir


@router.get("")
async def list_bots():
    """List all registered bots and their status."""
    bot_manager = get_bot_manager()
    bots = bot_manager.get_all_status()
    return {
        "bots": [info.to_dict() for info in bots.values()]
    }


@router.get("/{name}")
async def get_bot_status(name: str):
    """Get status of a specific bot."""
    bot_manager = get_bot_manager()
    info = bot_manager.get_status(name)
    if not info:
        raise HTTPException(status_code=404, detail=f"Bot '{name}' not found")
    return info.to_dict()


@router.post("/{name}/start", response_model=BotActionResponse)
async def start_bot(name: str):
    """Start a registered bot."""
    bot_manager = get_bot_manager()
    config_store = get_config_store()

    try:
        if name not in bot_manager.list_bots():
            token = config_store.get(f"bots.{name}.token", "")
            if not token:
                raise HTTPException(
                    status_code=400,
                    detail=f"No token configured for bot '{name}'"
                )

            if name == "telegram":
                from agent.interfaces.messenger.telegram import create_telegram_bot
                bot_manager.register(
                    name,
                    create_telegram_bot,
                    token=token,
                    provider=_provider,
                    model=_model,
                    working_dir=_working_dir,
                )
            elif name == "discord":
                from agent.interfaces.messenger.discord import create_discord_bot
                bot_manager.register(
                    name,
                    create_discord_bot,
                    token=token,
                    provider=_provider,
                    model=_model,
                    working_dir=_working_dir,
                )
            else:
                raise HTTPException(
                    status_code=400,
                    detail=f"Unknown bot type: {name}"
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
    bot_manager = get_bot_manager()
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
    bot_manager = get_bot_manager()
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
