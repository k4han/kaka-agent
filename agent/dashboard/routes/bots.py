"""Bot management routes — start, stop, restart, status."""

from fastapi import APIRouter, HTTPException

from agent.services.bots.bot_manager import BotManager, BotStatus
from agent.services.bots.bot_registry import KNOWN_FACTORIES
from agent.services.core.config_store import ConfigStore
from agent.services.core.provider import services

from ..schemas import BotActionResponse

router = APIRouter(tags=["bots"])

_working_dir = None


def configure(provider=None, model=None, working_dir=None):
    """Configure bot route context (called from app factory)."""
    global _working_dir
    _working_dir = working_dir


@router.get("")
async def list_bots():
    """List all known bot types and their status."""
    bot_manager = services.get(BotManager)
    config_store = services.get(ConfigStore)
    registered = bot_manager.get_all_status()

    result = []
    for name in KNOWN_FACTORIES:
        if name in registered:
            entry = registered[name].to_dict()
        else:
            entry = {"name": name, "status": "stopped", "error": None, "started_at": None, "message_count": 0}
        entry["token_configured"] = bool(config_store.get(f"bots.{name}.token", ""))
        entry["enabled"] = bool(config_store.get(f"bots.{name}.enabled", False))
        result.append(entry)

    # Include any registered bots not in KNOWN_FACTORIES
    for name, info in registered.items():
        if name not in KNOWN_FACTORIES:
            entry = info.to_dict()
            entry["token_configured"] = bool(config_store.get(f"bots.{name}.token", ""))
            entry["enabled"] = bool(config_store.get(f"bots.{name}.enabled", False))
            result.append(entry)

    return {"bots": result}


@router.get("/{name}")
async def get_bot_status(name: str):
    """Get status of a specific bot."""
    bot_manager = services.get(BotManager)
    info = bot_manager.get_status(name)
    if not info:
        raise HTTPException(status_code=404, detail=f"Bot '{name}' not found")
    return info.to_dict()


@router.post("/{name}/start", response_model=BotActionResponse)
async def start_bot(name: str):
    """Start a registered bot."""
    from agent.core.agent_runtime import AgentRuntimeProvider
    from agent.interfaces.profiles import DISCORD_PROFILE, TELEGRAM_PROFILE

    bot_manager = services.get(BotManager)
    config_store = services.get(ConfigStore)
    runtime_provider = services.get(AgentRuntimeProvider)

    profile_map = {"telegram": TELEGRAM_PROFILE, "discord": DISCORD_PROFILE}

    try:
        bot_manager.register(
            name,
            working_dir=_working_dir,
            facade=runtime_provider.get_default_facade(),
            interface_profile=profile_map.get(name),
        )

        info = await bot_manager.start(name)

        if info.status == BotStatus.RUNNING:
            config_store.set(f"bots.{name}.enabled", True)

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
    bot_manager = services.get(BotManager)
    config_store = services.get(ConfigStore)
    try:
        info = await bot_manager.stop(name)
        config_store.set(f"bots.{name}.enabled", False)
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
    bot_manager = services.get(BotManager)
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
