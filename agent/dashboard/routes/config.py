"""Config routes — CRUD for application configuration."""

from fastapi import APIRouter, HTTPException

from agent.providers.factory import get_default_model_catalog
from agent.services.config_store import ConfigStore
from agent.services.registry import ServiceRegistry

from ..schemas import ConfigUpdateRequest, ModelCatalogUpdateRequest

router = APIRouter(tags=["config"])


@router.get("")
async def get_config():
    """Get all configuration."""
    config_store = ServiceRegistry.get(ConfigStore)
    return config_store.get_all()


@router.get("/models")
async def get_model_catalog():
    """Get raw model catalog from config, with normalized runtime fallback."""
    config_store = ServiceRegistry.get(ConfigStore)
    configured_models = config_store.get("agent.models") or []
    if isinstance(configured_models, list) and configured_models:
        return {"models": configured_models}

    return {
        "models": get_default_model_catalog(include_unconfigured=True),
    }


@router.post("/models")
async def update_model_catalog(request: ModelCatalogUpdateRequest):
    """Replace model catalog list used by ACP picker and dashboard."""
    config_store = ServiceRegistry.get(ConfigStore)
    normalized_models = get_default_model_catalog(
        configured_models=request.models,
        include_unconfigured=True,
    )
    config_store.set("agent.models", normalized_models)
    return {"status": "updated", "count": len(normalized_models)}


@router.get("/models/options")
async def get_model_options():
    """Get normalized model options for UI selectors."""
    config_store = ServiceRegistry.get(ConfigStore)
    configured_models = config_store.get("agent.models") or []

    options = get_default_model_catalog(
        configured_models=configured_models,
        include_unconfigured=True,
    )
    return {"options": options}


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
