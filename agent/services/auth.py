"""Auth Service — Quản lý xác thực cho dashboard.

- JWT token lưu trong HttpOnly cookie
- Phụ thuộc UserStore để tra cứu user
"""

import logging
import secrets
import time
from typing import Optional

import jwt

from agent.config import settings
from agent.services.secret_store import get_secret_store
from agent.services.user_store import get_user_store

logger = logging.getLogger(__name__)


class AuthService:
    """Quản lý xác thực dashboard.

    - Phụ thuộc UserStore để kiểm tra password
    - JWT secret lưu tại ``auth.jwt_secret`` trong SecretStore
    """

    def __init__(self, secret_store=None, user_store=None):
        self._secrets = secret_store or get_secret_store()
        self._users = user_store or get_user_store()
        self._ensure_defaults()

        # Rate limiting — in-memory
        self._login_attempts: list[float] = []
        self._locked_until: float = 0

    # ── Setup ────────────────────────────────────────────────

    def _ensure_defaults(self) -> None:
        """Khởi tạo JWT secret nếu chưa có."""
        if not self._secrets.get("auth.jwt_secret"):
            self._secrets.set("auth.jwt_secret", secrets.token_hex(32))

    # ── Properties ───────────────────────────────────────────

    @property
    def _jwt_secret(self) -> str:
        return self._secrets.get("auth.jwt_secret", "")

    # ── Rate Limiting ────────────────────────────────────────

    def _check_rate_limit(self) -> bool:
        """Kiểm tra rate limit. Trả về True nếu được phép thử."""
        now = time.time()

        # Đang bị lock?
        if now < self._locked_until:
            return False

        # Xóa attempts cũ hơn 60s
        self._login_attempts = [t for t in self._login_attempts if now - t < 60]

        if len(self._login_attempts) >= settings.auth.max_login_attempts:
            self._locked_until = now + settings.auth.lockout_duration
            self._login_attempts.clear()
            logger.warning("Login rate limit exceeded — locked for %ds", settings.auth.lockout_duration)
            return False

        return True

    def _record_attempt(self) -> None:
        self._login_attempts.append(time.time())

    @property
    def lockout_remaining(self) -> int:
        """Số giây còn lại bị lock. 0 nếu không bị lock."""
        remaining = self._locked_until - time.time()
        return max(0, int(remaining))

    # ── Password ─────────────────────────────────────────────

    def change_password(self, user_id: str, old_password: str, new_password: str) -> bool:
        """Đổi mật khẩu. Trả về True nếu thành công."""
        return self._users.change_password(user_id, old_password, new_password)

    # ── JWT Token ────────────────────────────────────────────

    def create_token(self, user_id: str, username: str, role: str) -> str:
        """Tạo JWT session token."""
        payload = {
            "sub": user_id,
            "username": username,
            "role": role,
            "iat": int(time.time()),
            "exp": int(time.time()) + settings.auth.session_expiry,
        }
        return jwt.encode(payload, self._jwt_secret, algorithm="HS256")

    def verify_token(self, token: str) -> Optional[dict]:
        """Verify JWT token. Trả về payload nếu hợp lệ, None nếu không."""
        try:
            payload = jwt.decode(token, self._jwt_secret, algorithms=["HS256"])
            return payload
        except jwt.ExpiredSignatureError:
            return None
        except jwt.InvalidTokenError:
            return None

    # ── Login Flow ───────────────────────────────────────────

    def login(self, username: str, password: str) -> dict:
        """Xử lý login. Trả về dict với status và token nếu thành công.

        Returns:
            {"ok": True, "token": "...", "must_change_password": bool}
            hoặc {"ok": False, "error": "..."}
        """
        if not self._check_rate_limit():
            remaining = self.lockout_remaining
            return {
                "ok": False,
                "error": f"Quá nhiều lần thử. Thử lại sau {remaining}s.",
                "locked_until": remaining,
            }

        self._record_attempt()

        user = self._users.verify_password(username, password)
        if not user:
            return {"ok": False, "error": "Tên đăng nhập hoặc mật khẩu không đúng"}

        # Xóa attempts khi login thành công
        self._login_attempts.clear()

        token = self.create_token(user.id, user.username, user.role)
        return {
            "ok": True,
            "token": token,
            "must_change_password": user.must_change_password,
        }


# ── Singleton (via ServiceRegistry) ──────────────────────────


def get_auth_service() -> AuthService:
    """Lấy singleton AuthService instance."""
    from agent.services.registry import ServiceRegistry
    return ServiceRegistry.get(AuthService)
