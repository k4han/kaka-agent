"""Provider routes — manage dashboard-configured providers and model discovery."""

from __future__ import annotations

import re
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException

from agent.core.llm_cache import clear_llm_cache
from agent.providers.factory import (
    get_builtin_provider_catalog,
    get_builtin_provider_specs,
)
from agent.services.core.config_store import ConfigStore
from agent.services.core.provider import services

from ..schemas import (
    OpenAICompatibleModelFetchRequest,
    ProviderCreateRequest,
    ProviderUpdateRequest,
)

router = APIRouter(tags=["providers"])


def _invalidate_runtime_llm_cache() -> None:
    """Ensure runtime picks up fresh provider config on next request."""
    try:
        clear_llm_cache()
    except Exception:
        pass


def _slugify_provider_id(value: str) -> str:
    candidate = re.sub(r"[^a-z0-9_-]+", "-", str(value or "").strip().lower())
    candidate = candidate.strip("-")
    return candidate


def _get_provider_map(config_store: ConfigStore) -> dict[str, dict[str, Any]]:
    raw = config_store.get("agent.providers")
    if isinstance(raw, dict):
        result: dict[str, dict[str, Any]] = {}
        for provider_id, provider_cfg in raw.items():
            if isinstance(provider_cfg, dict):
                normalized = str(provider_id or "").strip()
                if normalized:
                    result[normalized] = dict(provider_cfg)
        return result
    return {}


def _save_provider_map(config_store: ConfigStore, provider_map: dict[str, dict[str, Any]]) -> None:
    config_store.set("agent.providers", provider_map)


def _sanitize_models(models: list[str] | None) -> list[str]:
    if not models:
        return []
    values: list[str] = []
    seen: set[str] = set()
    for item in models:
        model_name = str(item or "").strip()
        if not model_name:
            continue
        if model_name in seen:
            continue
        seen.add(model_name)
        values.append(model_name)
    return values


def _provider_with_secret_state(config_store: ConfigStore, provider_id: str, item: dict[str, Any]) -> dict[str, Any]:
    output = dict(item)
    output["provider_id"] = provider_id
    api_key = config_store.get(f"agent.providers.{provider_id}.api_key")
    output["api_key_configured"] = bool(str(api_key or "").strip())
    return output


@router.get("/builtin")
async def list_builtin_providers():
    """Return built-in provider templates for dropdown options."""
    return {"providers": get_builtin_provider_catalog()}


@router.get("")
async def list_configured_providers():
    """Return currently configured providers with secret-state metadata."""
    config_store = services.get(ConfigStore)
    provider_map = _get_provider_map(config_store)

    output = [
        _provider_with_secret_state(config_store, provider_id, item)
        for provider_id, item in provider_map.items()
    ]
    output.sort(key=lambda x: str(x.get("provider_id") or ""))
    return {"providers": output}


@router.post("")
async def create_provider(request: ProviderCreateRequest):
    """Create provider config for dashboard-managed runtime providers."""
    config_store = services.get(ConfigStore)
    provider_map = _get_provider_map(config_store)
    builtin_specs = get_builtin_provider_specs()

    provider_type = str(request.type or "").strip().lower()
    if provider_type not in {"builtin", "openai_compatible"}:
        raise HTTPException(status_code=400, detail="Invalid provider type")

    if provider_type == "builtin":
        builtin_key = str(request.builtin_key or "").strip().lower()
        if not builtin_key:
            raise HTTPException(status_code=400, detail="builtin_key is required")
        if builtin_key not in builtin_specs:
            raise HTTPException(status_code=400, detail=f"Unknown built-in provider: {builtin_key}")

        if builtin_key in provider_map:
            raise HTTPException(status_code=409, detail=f"Provider '{builtin_key}' already exists")

        spec = builtin_specs[builtin_key]
        if not bool(spec.get("runtime_supported", True)):
            raise HTTPException(
                status_code=400,
                detail=f"Built-in provider '{builtin_key}' is not supported at runtime yet",
            )

        provider_id = builtin_key
        models = _sanitize_models(request.models) or list(spec.get("models") or [])
        default_model = str(spec.get("default_model") or "").strip() or (models[0] if models else "")

        provider_map[provider_id] = {
            "type": "builtin",
            "provider_id": provider_id,
            "builtin_key": builtin_key,
            "display_name": str(request.display_name or spec.get("display_name") or provider_id),
            "base_url": str(spec.get("base_url") or "").strip() or None,
            "models": models,
            "default_model": default_model,
            "enabled": bool(request.enabled),
            "runtime_supported": bool(spec.get("runtime_supported", True)),
        }

        _save_provider_map(config_store, provider_map)
        _invalidate_runtime_llm_cache()

        api_key = str(request.api_key or "").strip()
        if api_key:
            config_store.set(f"agent.providers.{provider_id}.api_key", api_key)
        return {
            "status": "created",
            "provider_id": provider_id,
            "provider": _provider_with_secret_state(config_store, provider_id, provider_map[provider_id]),
        }

    provider_id = _slugify_provider_id(request.provider_id or "")
    if not provider_id:
        raise HTTPException(status_code=400, detail="provider_id is required")
    if provider_id in provider_map:
        raise HTTPException(status_code=409, detail=f"Provider '{provider_id}' already exists")

    models = _sanitize_models(request.models)
    if not models:
        raise HTTPException(status_code=400, detail="At least one model is required")

    base_url = str(request.base_url or "").strip()
    if not base_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="base_url must start with http:// or https://")

    api_key = str(request.api_key or "").strip()
    if not api_key:
        raise HTTPException(status_code=400, detail="api_key is required")

    provider_map[provider_id] = {
        "type": "openai_compatible",
        "provider_id": provider_id,
        "display_name": str(request.display_name or provider_id),
        "base_url": base_url.rstrip("/"),
        "models": models,
        "default_model": models[0],
        "enabled": bool(request.enabled),
        "runtime_supported": True,
    }

    _save_provider_map(config_store, provider_map)
    _invalidate_runtime_llm_cache()
    config_store.set(f"agent.providers.{provider_id}.api_key", api_key)
    return {
        "status": "created",
        "provider_id": provider_id,
        "provider": _provider_with_secret_state(config_store, provider_id, provider_map[provider_id]),
    }


@router.put("/{provider_id}")
async def update_provider(provider_id: str, request: ProviderUpdateRequest):
    """Update an existing provider config."""
    config_store = services.get(ConfigStore)
    provider_map = _get_provider_map(config_store)
    normalized_id = str(provider_id or "").strip()

    if normalized_id not in provider_map:
        raise HTTPException(status_code=404, detail=f"Provider '{normalized_id}' not found")

    current = provider_map[normalized_id]
    provider_type = str(request.type or current.get("type") or "").strip().lower()

    if request.display_name is not None:
        current["display_name"] = str(request.display_name or normalized_id)
    if request.enabled is not None:
        current["enabled"] = bool(request.enabled)

    if provider_type == "openai_compatible":
        if request.base_url is not None:
            base_url = str(request.base_url or "").strip()
            if not base_url.startswith(("http://", "https://")):
                raise HTTPException(status_code=400, detail="base_url must start with http:// or https://")
            current["base_url"] = base_url.rstrip("/")

        if request.models is not None:
            models = _sanitize_models(request.models)
            if not models:
                raise HTTPException(status_code=400, detail="At least one model is required")
            current["models"] = models
            current["default_model"] = models[0]

    provider_map[normalized_id] = current
    _save_provider_map(config_store, provider_map)
    _invalidate_runtime_llm_cache()

    if request.api_key is not None:
        api_key = str(request.api_key or "").strip()
        if api_key:
            config_store.set(f"agent.providers.{normalized_id}.api_key", api_key)

    return {
        "status": "updated",
        "provider_id": normalized_id,
        "provider": _provider_with_secret_state(config_store, normalized_id, current),
    }


@router.delete("/{provider_id}")
async def delete_provider(provider_id: str):
    """Delete provider config and attached secrets."""
    config_store = services.get(ConfigStore)
    provider_map = _get_provider_map(config_store)
    normalized_id = str(provider_id or "").strip()

    if normalized_id not in provider_map:
        raise HTTPException(status_code=404, detail=f"Provider '{normalized_id}' not found")

    del provider_map[normalized_id]
    _save_provider_map(config_store, provider_map)
    _invalidate_runtime_llm_cache()

    # Delete API key
    config_store.delete(f"agent.providers.{normalized_id}.api_key")

    return {"status": "deleted", "provider_id": normalized_id}


@router.post("/openai-compatible/test")
async def test_openai_compatible_connection(request: OpenAICompatibleModelFetchRequest):
    """Test connectivity to an OpenAI-compatible endpoint."""
    base_url = str(request.base_url or "").strip().rstrip("/")
    if not base_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="base_url must start with http:// or https://")

    headers: dict[str, str] = {}
    api_key = str(request.api_key or "").strip()
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    target = f"{base_url}/models"
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            response = await client.get(target, headers=headers)
    except Exception as exc:
        return {"ok": False, "message": f"Không thể kết nối: {exc}"}

    if response.status_code == 401:
        return {"ok": False, "message": "API key không hợp lệ (401 Unauthorized)"}
    if response.status_code == 404:
        return {"ok": False, "message": f"Endpoint không tồn tại: {target}"}
    if not response.is_success:
        return {"ok": False, "message": f"Server trả về lỗi {response.status_code}"}

    try:
        payload = response.json()
        models = payload.get("data") if isinstance(payload, dict) else []
        count = len(models) if isinstance(models, list) else 0
        return {"ok": True, "message": f"Kết nối thành công — {count} model khả dụng"}
    except Exception:
        return {"ok": True, "message": "Kết nối thành công"}


@router.post("/openai-compatible/models")
async def fetch_openai_compatible_models(request: OpenAICompatibleModelFetchRequest):
    """Fetch model ids from OpenAI-compatible /models endpoint."""
    base_url = str(request.base_url or "").strip().rstrip("/")
    if not base_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="base_url must start with http:// or https://")

    headers: dict[str, str] = {}
    api_key = str(request.api_key or "").strip()
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    target = f"{base_url}/models"

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            response = await client.get(target, headers=headers)
            response.raise_for_status()
            payload = response.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Cannot fetch models from {target}: {exc}") from exc

    items = payload.get("data") if isinstance(payload, dict) else []
    if not isinstance(items, list):
        items = []

    models: list[str] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        model_id = str(item.get("id") or "").strip()
        if not model_id or model_id in seen:
            continue
        seen.add(model_id)
        models.append(model_id)

    return {"models": models, "count": len(models)}
