"""Config routes — CRUD for application configuration."""

from fastapi import APIRouter, HTTPException

from agent.services.config_store import get_config_store

from ..schemas import ConfigUpdateRequest

router = APIRouter(tags=["config"])


@router.get("")
async def get_config():
    """Get all configuration."""
    config_store = get_config_store()
    return config_store.get_all()


@router.post("")
async def update_config(request: ConfigUpdateRequest):
    """Update a configuration value."""
    config_store = get_config_store()
    config_store.set(request.key, request.value)
    return {"status": "updated", "key": request.key}


@router.get("/{key:path}")
async def get_config_value(key: str):
    """Get a specific configuration value."""
    config_store = get_config_store()
    value = config_store.get(key)
    if value is None:
        raise HTTPException(status_code=404, detail=f"Config key '{key}' not found")
    return {"key": key, "value": value}
