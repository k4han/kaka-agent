"""Auth Service — Dashboard authentication management.

- JWT token stored in HttpOnly cookie
- Depends on UserStore for user lookup
"""

import logging
import secrets
import time
from typing import Optional

import jwt

from agent.config import settings
from agent.services.core.config_store import ConfigStore
from agent.services.auth.user_store import UserStore

logger = logging.getLogger(__name__)


class AuthService:
    """Dashboard authentication management.

    - Depends on UserStore for password verification
    - JWT secret stored at ``auth.jwt_secret`` in ConfigStore
    """

    def __init__(self, config_store: ConfigStore, user_store: UserStore):
        self._config = config_store
        self._users = user_store
        self._ensure_defaults()

        # Rate limiting — in-memory
        self._login_attempts: list[float] = []
        self._locked_until: float = 0

    # ── Setup ────────────────────────────────────────────────

    def _ensure_defaults(self) -> None:
        """Initialize JWT secret if not exists."""
        if not self._config.get("auth.jwt_secret"):
            self._config.set("auth.jwt_secret", secrets.token_hex(32))

    # ── Properties ───────────────────────────────────────────

    @property
    def _jwt_secret(self) -> str:
        return self._config.get("auth.jwt_secret", "")

    # ── Rate Limiting ────────────────────────────────────────

    def _check_rate_limit(self) -> bool:
        """Check rate limit. Returns True if allowed to try."""
        now = time.time()

        # Currently locked?
        if now < self._locked_until:
            return False

        # Clear attempts older than 60s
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
        """Seconds remaining until lock expires. 0 if not locked."""
        remaining = self._locked_until - time.time()
        return max(0, int(remaining))

    # ── Password ─────────────────────────────────────────────

    def change_password(self, user_id: str, old_password: str, new_password: str) -> bool:
        """Change password. Returns True if successful."""
        return self._users.change_password(user_id, old_password, new_password)

    # ── JWT Token ────────────────────────────────────────────

    def create_token(self, user_id: str, username: str, role: str) -> str:
        """Create JWT session token."""
        payload = {
            "sub": user_id,
            "username": username,
            "role": role,
            "iat": int(time.time()),
            "exp": int(time.time()) + settings.auth.session_expiry,
        }
        return jwt.encode(payload, self._jwt_secret, algorithm="HS256")

    def verify_token(self, token: str) -> Optional[dict]:
        """Verify JWT token. Returns payload if valid, None otherwise."""
        try:
            payload = jwt.decode(token, self._jwt_secret, algorithms=["HS256"])
            return payload
        except jwt.ExpiredSignatureError:
            return None
        except jwt.InvalidTokenError:
            return None

    # ── Login Flow ───────────────────────────────────────────

    def login(self, username: str, password: str) -> dict:
        """Process login. Returns dict with status and token if successful.

        Returns:
            {"ok": True, "token": "...", "must_change_password": bool}
            or {"ok": False, "error": "..."}
        """
        if not self._check_rate_limit():
            remaining = self.lockout_remaining
            return {
                "ok": False,
                "error": f"Too many attempts. Try again after {remaining}s.",
                "locked_until": remaining,
            }

        self._record_attempt()

        user = self._users.verify_password(username, password)
        if not user:
            return {"ok": False, "error": "Invalid username or password"}

        # Clear attempts on successful login
        self._login_attempts.clear()

        token = self.create_token(user.id, user.username, user.role)
        return {
            "ok": True,
            "token": token,
            "must_change_password": user.must_change_password,
        }


