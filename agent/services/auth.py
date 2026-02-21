"""Auth Service — Quản lý xác thực cho dashboard.

Single-admin model:
- Mật khẩu mặc định: admin
- Bắt buộc đổi mật khẩu lần đầu đăng nhập
- JWT token lưu trong HttpOnly cookie
- Password hash + JWT secret lưu trong SecretStore (sqlite)
"""

import logging
import secrets
import time
from typing import Optional

import bcrypt as _bcrypt
import jwt

from agent.config import settings
from agent.services.secret_store import get_secret_store

logger = logging.getLogger(__name__)

# ── Constants ────────────────────────────────────────────────
# Moved to agent.config.AuthConfig



class AuthService:
    """Quản lý xác thực dashboard.

    - Password hash lưu tại ``auth.password_hash`` trong SecretStore
    - JWT secret tại ``auth.jwt_secret``
    - Trạng thái first-login tại ``auth.first_login``
    """

    def __init__(self, secret_store=None):
        self._secrets = secret_store or get_secret_store()
        self._secrets.start()  # Run migration if needed
        self._ensure_defaults()

        # Rate limiting — in-memory
        self._login_attempts: list[float] = []
        self._locked_until: float = 0

    # ── Setup ────────────────────────────────────────────────

    def _ensure_defaults(self) -> None:
        """Khởi tạo auth config nếu chưa có."""
        if not self._secrets.get("auth.password_hash"):
            # Hash mật khẩu mặc định "admin"
            self._secrets.set(
                "auth.password_hash",
                _bcrypt.hashpw(b"admin", _bcrypt.gensalt()).decode(),
            )
            self._secrets.set("auth.first_login", True)
            logger.info("Auth initialized with default password")

        if not self._secrets.get("auth.jwt_secret"):
            self._secrets.set("auth.jwt_secret", secrets.token_hex(32))

    # ── Properties ───────────────────────────────────────────

    @property
    def must_change_password(self) -> bool:
        """Trả về True nếu admin chưa đổi mật khẩu mặc định."""
        return bool(self._secrets.get("auth.first_login", True))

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

    def verify_password(self, password: str) -> bool:
        """Kiểm tra mật khẩu."""
        stored_hash = self._secrets.get("auth.password_hash", "")
        if not stored_hash:
            return False
        return _bcrypt.checkpw(
            password.encode(), stored_hash.encode()
        )

    def change_password(self, old_password: str, new_password: str) -> bool:
        """\u0110\u1ed5i mật khẩu. Trả về True nếu thành công."""
        if not self.verify_password(old_password):
            return False

        if len(new_password) < settings.auth.password_min_length:
            return False

        new_hash = _bcrypt.hashpw(
            new_password.encode(), _bcrypt.gensalt()
        ).decode()
        new_hash = _bcrypt.hashpw(
            new_password.encode(), _bcrypt.gensalt()
        ).decode()
        self._secrets.set("auth.password_hash", new_hash)
        self._secrets.set("auth.first_login", False)
        logger.info("Admin password changed")
        return True

    # ── JWT Token ────────────────────────────────────────────

    def create_token(self) -> str:
        """Tạo JWT session token."""
        payload = {
            "sub": "admin",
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

        # TODO: Sau này mở rộng check username từ DB
        if username != "admin":
             return {"ok": False, "error": "Tên đăng nhập hoặc mật khẩu không đúng"}

        if not self.verify_password(password):
            return {"ok": False, "error": "Tên đăng nhập hoặc mật khẩu không đúng"}

        # Xóa attempts khi login thành công
        self._login_attempts.clear()

        token = self.create_token()
        return {
            "ok": True,
            "token": token,
            "must_change_password": self.must_change_password,
        }


# ── Singleton (via ServiceRegistry) ──────────────────────────


def get_auth_service() -> AuthService:
    """Lấy singleton AuthService instance."""
    from agent.services.registry import ServiceRegistry
    return ServiceRegistry.get(AuthService)
