"""Auth routes — login, logout, change password, auth status."""

from typing import Optional

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response

from agent.config import settings
from agent.services.auth import AuthService
from agent.services.event_bus import Event, EventBus
from agent.services.registry import ServiceRegistry

from ..dependencies import require_auth
from ..schemas import ChangePasswordRequest, LoginRequest

router = APIRouter(tags=["auth"])


@router.get("/status")
async def auth_status(session_token: Optional[str] = Cookie(None)):
    """Check current auth status (public — no auth required)."""
    auth = ServiceRegistry.get(AuthService)
    authenticated = False
    must_change = False
    username = None
    role = None

    if session_token:
        payload = auth.verify_token(session_token)
        if payload:
            from agent.services.user_store import UserStore
            user = ServiceRegistry.get(UserStore).get_by_id(payload.get("sub"))
            if user and user.is_active:
                authenticated = True
                must_change = user.must_change_password
                username = user.username
                role = user.role

    return {
        "authenticated": authenticated,
        "must_change_password": must_change,
        "username": username,
        "role": role,
    }


@router.post("/login")
async def login(request: LoginRequest, response: Response):
    """Login with password. Sets HttpOnly session cookie."""
    auth = ServiceRegistry.get(AuthService)
    result = auth.login(request.username, request.password)

    if not result["ok"]:
        event_bus = ServiceRegistry.get(EventBus)
        await event_bus.publish(Event(
            type="audit",
            data={"action": "login_failed", "reason": result["error"]},
        ))
        raise HTTPException(status_code=401, detail=result["error"])

    response.set_cookie(
        key="session_token",
        value=result["token"],
        httponly=True,
        samesite="lax",
        max_age=settings.auth.session_expiry,
        path="/",
    )

    event_bus = ServiceRegistry.get(EventBus)
    await event_bus.publish(Event(
        type="audit",
        data={"action": "login_success"},
    ))

    return {
        "ok": True,
        "must_change_password": result["must_change_password"],
    }


@router.post("/change-password")
async def change_password(
    request: ChangePasswordRequest,
    response: Response,
    auth_data: dict = Depends(require_auth),
):
    """Change admin password. Requires valid session."""
    auth = ServiceRegistry.get(AuthService)

    if len(request.new_password) < settings.auth.password_min_length:
        raise HTTPException(
            status_code=400,
            detail=f"Mật khẩu mới phải có ít nhất {settings.auth.password_min_length} ký tự",
        )

    user_id = auth_data.get("sub")

    if not auth.change_password(user_id, request.old_password, request.new_password):
        raise HTTPException(
            status_code=400, detail="Mật khẩu cũ không đúng"
        )

    new_token = auth.create_token(user_id, auth_data.get("username"), auth_data.get("role"))
    response.set_cookie(
        key="session_token",
        value=new_token,
        httponly=True,
        samesite="lax",
        max_age=settings.auth.session_expiry,
        path="/",
    )

    event_bus = ServiceRegistry.get(EventBus)
    await event_bus.publish(Event(
        type="audit",
        data={"action": "password_changed"},
    ))

    return {"ok": True, "message": "Đã đổi mật khẩu thành công"}


@router.post("/logout")
async def logout(response: Response):
    """Logout — xóa session cookie."""
    response.delete_cookie(key="session_token", path="/")
    return {"ok": True}
