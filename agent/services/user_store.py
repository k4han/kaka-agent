"""User Store — Manages users table in SQLite.

Shared DB file with SecretStore (secrets.db).
Each user has a unique UUID, referenced by:
- AuthService (login/password)
- PairingService (channel ↔ user linking)
- SchedulerService (ownership)
- Future: long-term memory, preferences, etc.
"""

import logging
import sqlite3
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import bcrypt as _bcrypt

from agent.config import settings

logger = logging.getLogger(__name__)


# ── Data Model ───────────────────────────────────────────────


@dataclass
class User:
    """User entity."""

    id: str
    username: str
    password_hash: str
    display_name: str
    role: str  # "admin" | "user"
    is_active: bool
    must_change_password: bool
    created_at: float
    updated_at: float

    def to_dict(self) -> dict:
        """Public-safe dict (no password_hash)."""
        return {
            "id": self.id,
            "username": self.username,
            "display_name": self.display_name,
            "role": self.role,
            "is_active": self.is_active,
            "must_change_password": self.must_change_password,
            "created_at": self.created_at,
        }

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "User":
        return cls(
            id=row["id"],
            username=row["username"],
            password_hash=row["password_hash"],
            display_name=row["display_name"],
            role=row["role"],
            is_active=bool(row["is_active"]),
            must_change_password=bool(row["must_change_password"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


# ── User Store ───────────────────────────────────────────────


class UserStore:
    """Manages users table in SQLite — shared DB with SecretStore."""

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or settings.secret_store_sqlite_path
        self._ensure_db()

    def _ensure_db(self) -> None:
        """Create users table if not exists."""
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    username TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    display_name TEXT DEFAULT '',
                    role TEXT DEFAULT 'user',
                    is_active INTEGER DEFAULT 1,
                    must_change_password INTEGER DEFAULT 1,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
            """)
            conn.commit()

    # ── CRUD ─────────────────────────────────────────────────

    def create_user(
        self,
        username: str,
        password: str,
        role: str = "user",
        display_name: str = "",
        must_change_password: bool = True,
    ) -> Optional[User]:
        """Create new user. Returns None if username already exists."""
        now = time.time()
        user_id = str(uuid.uuid4())
        password_hash = _bcrypt.hashpw(
            password.encode(), _bcrypt.gensalt()
        ).decode()

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    """INSERT INTO users
                       (id, username, password_hash, display_name, role,
                        is_active, must_change_password, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?)""",
                    (
                        user_id,
                        username,
                        password_hash,
                        display_name or username,
                        role,
                        int(must_change_password),
                        now,
                        now,
                    ),
                )
                conn.commit()

            logger.info("User created: username=%s role=%s", username, role)
            return self.get_by_id(user_id)
        except sqlite3.IntegrityError:
            logger.warning("Username already exists: %s", username)
            return None

    def get_by_username(self, username: str) -> Optional[User]:
        """Find user by username."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute(
                "SELECT * FROM users WHERE username = ?", (username,)
            )
            row = cursor.fetchone()
            return User.from_row(row) if row else None

    def get_by_id(self, user_id: str) -> Optional[User]:
        """Find user by ID."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute(
                "SELECT * FROM users WHERE id = ?", (user_id,)
            )
            row = cursor.fetchone()
            return User.from_row(row) if row else None

    def list_users(self) -> list[User]:
        """List all users."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute(
                "SELECT * FROM users ORDER BY created_at"
            )
            return [User.from_row(row) for row in cursor.fetchall()]

    def update_user(self, user_id: str, **fields) -> bool:
        """Update user fields. Only supports: display_name, role, is_active."""
        allowed = {"display_name", "role", "is_active"}
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return False

        updates["updated_at"] = time.time()
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [user_id]

        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute(
                f"UPDATE users SET {set_clause} WHERE id = ?", values
            )
            conn.commit()
            return cursor.rowcount > 0

    def delete_user(self, user_id: str) -> bool:
        """Delete user. Cannot delete the last admin."""
        user = self.get_by_id(user_id)
        if not user:
            return False

        if user.role == "admin":
            # Count remaining admins
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.execute(
                    "SELECT COUNT(*) FROM users WHERE role = 'admin' AND id != ?",
                    (user_id,),
                )
                if cursor.fetchone()[0] == 0:
                    logger.warning("Cannot delete last admin user")
                    return False

        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
            conn.commit()
            logger.info("User deleted: %s", user_id)
            return True

    # ── Authentication ───────────────────────────────────────

    def verify_password(self, username: str, password: str) -> Optional[User]:
        """Verify password. Returns User if correct, None if wrong."""
        user = self.get_by_username(username)
        if not user or not user.is_active:
            return None

        if _bcrypt.checkpw(password.encode(), user.password_hash.encode()):
            return user
        return None

    def change_password(
        self, user_id: str, old_password: str, new_password: str
    ) -> bool:
        """Change password. Returns True if successful."""
        user = self.get_by_id(user_id)
        if not user:
            return False

        if not _bcrypt.checkpw(old_password.encode(), user.password_hash.encode()):
            return False

        if len(new_password) < settings.auth.password_min_length:
            return False

        new_hash = _bcrypt.hashpw(
            new_password.encode(), _bcrypt.gensalt()
        ).decode()

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """UPDATE users
                   SET password_hash = ?, must_change_password = 0, updated_at = ?
                   WHERE id = ?""",
                (new_hash, time.time(), user_id),
            )
            conn.commit()

        logger.info("Password changed for user: %s", user.username)
        return True

    # ── Bootstrap ────────────────────────────────────────────

    def ensure_admin(self, secret_store=None) -> None:
        """Create default admin user if no admin exists.

        If SecretStore has old auth.password_hash → migrate to users table.
        """
        # Check if admin already exists
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'admin'"
            )
            if cursor.fetchone()[0] > 0:
                return  # Admin already exists

        # Try migrate from SecretStore (old password)
        migrated = False
        if secret_store:
            old_hash = secret_store.get("auth.password_hash")
            if old_hash:
                now = time.time()
                user_id = str(uuid.uuid4())
                first_login = secret_store.get("auth.first_login", True)
                try:
                    with sqlite3.connect(self.db_path) as conn:
                        conn.execute(
                            """INSERT INTO users
                               (id, username, password_hash, display_name, role,
                                is_active, must_change_password, created_at, updated_at)
                               VALUES (?, ?, ?, ?, 'admin', 1, ?, ?, ?)""",
                            (user_id, "admin", old_hash, "Admin", int(first_login), now, now),
                        )
                        conn.commit()

                    # Remove old auth from SecretStore
                    secret_store.delete("auth.password_hash")
                    secret_store.delete("auth.first_login")
                    logger.info("Migrated admin user from SecretStore")
                    migrated = True
                except sqlite3.IntegrityError:
                    pass  # username "admin" already exists

        if not migrated:
            # Create default admin with password "admin"
            self.create_user(
                username="admin",
                password="admin",
                role="admin",
                display_name="Admin",
                must_change_password=True,
            )
            logger.info("Default admin user created (password: admin)")


