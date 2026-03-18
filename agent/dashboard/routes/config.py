"""Config routes — CRUD for application configuration."""

from fastapi import APIRouter, HTTPException

from agent.providers.factory import get_dashboard_configured_model_catalog
from agent.services.core.config_store import ConfigStore
from agent.services.core.provider import services

from ..schemas import ConfigBatchUpdateRequest, ConfigUpdateRequest

router = APIRouter(tags=["config"])


@router.get("")
async def get_config():
    """Get all configuration."""
    config_store = services.get(ConfigStore)
    return config_store.get_all()


@router.get("/models")
async def get_model_catalog():
    """Get model catalog from the single source of truth: agent.providers."""
    return {
        "models": get_dashboard_configured_model_catalog(include_unconfigured=True),
    }


@router.post("/models")
async def update_model_catalog():
    """Legacy endpoint disabled: model catalog is now derived from agent.providers."""
    raise HTTPException(
        status_code=400,
        detail="Model catalog is managed via /api/providers only.",
    )


@router.get("/models/options")
async def get_model_options():
    """Get normalized model options for UI selectors from agent.providers only."""
    options = get_dashboard_configured_model_catalog(include_unconfigured=True)
    return {"options": options}


@router.post("/batch")
async def batch_update_config(request: ConfigBatchUpdateRequest):
    """Update multiple configuration values in one request."""
    config_store = services.get(ConfigStore)
    for item in request.updates:
        config_store.set(item.key, item.value)
    return {"status": "updated", "saved": len(request.updates)}


@router.post("")
async def update_config(request: ConfigUpdateRequest):
    """Update a configuration value."""
    config_store = services.get(ConfigStore)
    config_store.set(request.key, request.value)
    return {"status": "updated", "key": request.key}


@router.get("/{key:path}")
async def get_config_value(key: str):
    """Get a specific configuration value."""
    config_store = services.get(ConfigStore)
    value = config_store.get(key)
    if value is None:
        raise HTTPException(status_code=404, detail=f"Config key '{key}' not found")
    return {"key": key, "value": value}
