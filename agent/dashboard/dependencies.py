"""Dashboard dependencies — FastAPI helpers."""

from typing import Optional

from fastapi import Cookie, HTTPException


async def require_auth(session_token: Optional[str] = Cookie(None)):
    """FastAPI dependency — require valid JWT session token."""
    from agent.services.auth import AuthService
    from agent.services.registry import ServiceRegistry
    if not session_token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    auth = ServiceRegistry.get(AuthService)
    payload = auth.verify_token(session_token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired session")
    return payload
