"""Config routes — CRUD for application configuration."""

from fastapi import APIRouter, HTTPException

from agent.services.config_store import ConfigStore
from agent.services.registry import ServiceRegistry

from ..schemas import ConfigUpdateRequest

router = APIRouter(tags=["config"])


@router.get("")
async def get_config():
    """Get all configuration."""
    config_store = ServiceRegistry.get(ConfigStore)
    return config_store.get_all()


@router.post("")
async def update_config(request: ConfigUpdateRequest):
    """Update a configuration value."""
    config_store = ServiceRegistry.get(ConfigStore)
    config_store.set(request.key, request.value)
    return {"status": "updated", "key": request.key}


@router.get("/{key:path}")
async def get_config_value(key: str):
    """Get a specific configuration value."""
    config_store = ServiceRegistry.get(ConfigStore)
    value = config_store.get(key)
    if value is None:
        raise HTTPException(status_code=404, detail=f"Config key '{key}' not found")
    return {"key": key, "value": value}
