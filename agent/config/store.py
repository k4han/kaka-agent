"""Config Store — Unified configuration storage using SQLite.

Single source of truth for ALL application config (including secrets).
Replaces the old dual ConfigStore (YAML) + SecretStore (SQLite) approach.

Default values loaded from agent.config.settings.
User customization via dashboard UI or CLI commands.
Data persisted in ~/.kaka-agent/data/config.db.
"""

import asyncio
import json
import logging
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

_SENSITIVE_KEYS = frozenset({
    "auth.jwt_secret",
    "auth.password_hash",
    "auth.first_login",
})

_SENSITIVE_TERMS = frozenset({
    "token", "password", "secret", "credentials", "api_key", "apikey",
})


def _build_default_config() -> Dict[str, Any]:
    """Build default config from settings — no hardcoded defaults here."""
    from agent.config import settings

    return {
        "agent": {
            "default_model": settings.default_model,
            "working_dir": settings.working_dir,
            "providers": {},
            "recursion_limit": settings.recursion_limit,
        },
        "bots": settings.bots.model_dump(),
        "dashboard": settings.dashboard.model_dump(),
        "acp": settings.acp.model_dump(),
        "scheduler": {
            "enabled": settings.scheduler.enabled,
            "timezone": settings.scheduler.timezone,
            "max_jobs_per_user": settings.scheduler.max_jobs_per_user,
        },
    }


class ConfigStore:
    """Unified configuration storage using SQLite.

    Flat key-value store with dot-notation keys. Dicts are flattened into
    leaf keys on write and reconstructed on section reads.

    Sensitive values (tokens, API keys) are flagged and masked in get_all().
    """

    def __init__(self, db_path: Optional[str] = None, event_bus=None):
        from agent.config import settings
        self._db_path = db_path or settings.config_db_path
        self._event_bus = event_bus
        self._ensure_db()

    def _ensure_db(self) -> None:
        Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self._db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS config (
                    key        TEXT PRIMARY KEY,
                    value      TEXT NOT NULL,
                    sensitive  INTEGER DEFAULT 0,
                    updated_at REAL NOT NULL
                )
            """)
            conn.commit()

    # ------------------------------------------------------------------
    # Sensitive detection
    # ------------------------------------------------------------------

    @staticmethod
    def is_sensitive(key: str) -> bool:
        if key in _SENSITIVE_KEYS:
            return True
        if key.startswith("paired_channels."):
            return True
        last_part = key.lower().rsplit(".", 1)[-1]
        for term in _SENSITIVE_TERMS:
            if term in last_part:
                return True
        return False

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _flatten_dict(prefix: str, data: dict) -> list[tuple[str, Any]]:
        """Flatten nested dict into (dot_key, leaf_value) pairs."""
        pairs: list[tuple[str, Any]] = []
        for k, v in data.items():
            full_key = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict) and v:
                pairs.extend(ConfigStore._flatten_dict(full_key, v))
            else:
                pairs.append((full_key, v))
        return pairs

    @staticmethod
    def _reconstruct_dict(prefix: str, rows: list[tuple[str, str]]) -> dict:
        """Reconstruct nested dict from flat (key, json_value) pairs."""
        result: dict = {}
        prefix_len = len(prefix) + 1 if prefix else 0
        for key, json_value in rows:
            relative_key = key[prefix_len:]
            parts = relative_key.split(".")
            current = result
            for part in parts[:-1]:
                if part not in current or not isinstance(current[part], dict):
                    current[part] = {}
                current = current[part]
            current[parts[-1]] = json.loads(json_value)
        return result

    def _get_children(self, prefix: str) -> list[tuple[str, str]]:
        """Get all rows whose key starts with prefix (dot boundary)."""
        with sqlite3.connect(self._db_path) as conn:
            cursor = conn.execute(
                "SELECT key, value FROM config WHERE key LIKE ?",
                (f"{prefix}.%",),
            )
            return cursor.fetchall()

    # ------------------------------------------------------------------
    # Core API
    # ------------------------------------------------------------------

    def get(self, key: str, default: Any = None) -> Any:
        """Get a config value by dot-notation key.

        Resolution order:
        1. Check children keys (section read) → reconstruct dict
        2. Exact key match → return parsed value
        3. Fallback to settings
        4. Return default
        """
        children = self._get_children(key)
        if children:
            return self._reconstruct_dict(key, children)

        with sqlite3.connect(self._db_path) as conn:
            cursor = conn.execute(
                "SELECT value FROM config WHERE key = ?", (key,)
            )
            row = cursor.fetchone()
            if row is not None:
                return json.loads(row[0])

        # Fallback to settings
        from agent.config import settings
        val = settings
        try:
            for part in key.split("."):
                if hasattr(val, part):
                    val = getattr(val, part)
                elif isinstance(val, dict) and part in val:
                    val = val[part]
                else:
                    raise AttributeError
            return val
        except (AttributeError, TypeError):
            pass

        return default

    def set(self, key: str, value: Any) -> None:
        """Set a config value. Dicts are flattened into leaf keys."""
        now = time.time()

        with sqlite3.connect(self._db_path) as conn:
            if isinstance(value, dict):
                # Delete exact key and all children
                conn.execute(
                    "DELETE FROM config WHERE key = ? OR key LIKE ?",
                    (key, f"{key}.%"),
                )
                if value:
                    pairs = self._flatten_dict(key, value)
                    for leaf_key, leaf_value in pairs:
                        sensitive = 1 if self.is_sensitive(leaf_key) else 0
                        conn.execute(
                            "INSERT OR REPLACE INTO config (key, value, sensitive, updated_at) "
                            "VALUES (?, ?, ?, ?)",
                            (leaf_key, json.dumps(leaf_value), sensitive, now),
                        )
                else:
                    # Empty dict — store marker
                    conn.execute(
                        "INSERT OR REPLACE INTO config (key, value, sensitive, updated_at) "
                        "VALUES (?, ?, 0, ?)",
                        (key, json.dumps({}), now),
                    )
            else:
                sensitive = 1 if self.is_sensitive(key) else 0
                conn.execute(
                    "INSERT OR REPLACE INTO config (key, value, sensitive, updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    (key, json.dumps(value), sensitive, now),
                )
            conn.commit()

        self._publish_config_change(key, value)

    def delete(self, key: str) -> None:
        """Delete a key and all its children."""
        with sqlite3.connect(self._db_path) as conn:
            conn.execute(
                "DELETE FROM config WHERE key = ? OR key LIKE ?",
                (key, f"{key}.%"),
            )
            conn.commit()

    def get_all(self) -> Dict[str, Any]:
        """Get entire config as nested dict. Sensitive values are masked."""
        with sqlite3.connect(self._db_path) as conn:
            cursor = conn.execute("SELECT key, value, sensitive FROM config ORDER BY key")
            rows = cursor.fetchall()

        result: dict = {}
        for key, json_value, sensitive in rows:
            parts = key.split(".")
            current = result
            for part in parts[:-1]:
                if part not in current or not isinstance(current[part], dict):
                    current[part] = {}
                current = current[part]
            if sensitive:
                current[parts[-1]] = "***"
            else:
                current[parts[-1]] = json.loads(json_value)
        return result

    def get_all_flat(self) -> Dict[str, Any]:
        """Get all config as flat {key: value} dict. Sensitive values masked."""
        with sqlite3.connect(self._db_path) as conn:
            cursor = conn.execute("SELECT key, value, sensitive FROM config")
            rows = cursor.fetchall()

        result: dict = {}
        for key, json_value, sensitive in rows:
            result[key] = "***" if sensitive else json.loads(json_value)
        return result

    # ------------------------------------------------------------------
    # Section helpers
    # ------------------------------------------------------------------

    def get_section(self, prefix: str) -> Dict[str, Any]:
        """Get a config section as nested dict."""
        children = self._get_children(prefix)
        if children:
            return self._reconstruct_dict(prefix, children)
        # Check exact key (e.g. stored as empty dict)
        with sqlite3.connect(self._db_path) as conn:
            cursor = conn.execute("SELECT value FROM config WHERE key = ?", (prefix,))
            row = cursor.fetchone()
            if row is not None:
                return json.loads(row[0])
        return {}

    def set_section(self, prefix: str, data: dict) -> None:
        """Atomically replace all keys under prefix."""
        now = time.time()
        with sqlite3.connect(self._db_path) as conn:
            conn.execute(
                "DELETE FROM config WHERE key = ? OR key LIKE ?",
                (prefix, f"{prefix}.%"),
            )
            if data:
                pairs = self._flatten_dict(prefix, data)
                for leaf_key, leaf_value in pairs:
                    sensitive = 1 if self.is_sensitive(leaf_key) else 0
                    conn.execute(
                        "INSERT OR REPLACE INTO config (key, value, sensitive, updated_at) "
                        "VALUES (?, ?, ?, ?)",
                        (leaf_key, json.dumps(leaf_value), sensitive, now),
                    )
            conn.commit()
        self._publish_config_change(prefix, data)

    # ------------------------------------------------------------------
    # Bootstrap & Migration
    # ------------------------------------------------------------------

    def bootstrap_defaults(self) -> None:
        """Populate DB with defaults from Settings if DB is empty."""
        with sqlite3.connect(self._db_path) as conn:
            cursor = conn.execute("SELECT COUNT(*) FROM config")
            if cursor.fetchone()[0] > 0:
                return

        defaults = _build_default_config()
        pairs = self._flatten_dict("", defaults)
        now = time.time()
        with sqlite3.connect(self._db_path) as conn:
            for key, value in pairs:
                sensitive = 1 if self.is_sensitive(key) else 0
                conn.execute(
                    "INSERT OR IGNORE INTO config (key, value, sensitive, updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    (key, json.dumps(value), sensitive, now),
                )
            conn.commit()
        logger.info("Bootstrapped default config into DB")

    def migrate_from_legacy(self) -> None:
        """Migrate data from legacy YAML config + secrets.db into unified DB.

        Only runs once — skips if config.db already has data.
        """
        with sqlite3.connect(self._db_path) as conn:
            cursor = conn.execute("SELECT COUNT(*) FROM config")
            if cursor.fetchone()[0] > 0:
                return  # Already migrated or bootstrapped

        migrated_count = 0

        # 1. Read legacy YAML
        yaml_path = Path(self._db_path).parent.parent / "config.yaml"
        yaml_data: dict = {}
        if yaml_path.exists():
            try:
                import yaml
                with open(yaml_path, "r", encoding="utf-8") as f:
                    yaml_data = yaml.safe_load(f) or {}
                logger.info("Read legacy YAML config from %s", yaml_path)
            except Exception as e:
                logger.warning("Failed to read legacy YAML: %s", e)

        # 2. Read legacy secrets.db
        from agent.config import settings
        secrets_db_path = settings.secret_store_sqlite_path
        secrets_data: dict = {}
        if Path(secrets_db_path).exists():
            try:
                with sqlite3.connect(secrets_db_path) as sconn:
                    # Check if secrets table exists
                    cursor = sconn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name='secrets'"
                    )
                    if cursor.fetchone():
                        cursor = sconn.execute("SELECT key, value FROM secrets")
                        for key, json_val in cursor.fetchall():
                            try:
                                secrets_data[key] = json.loads(json_val)
                            except json.JSONDecodeError:
                                pass
                logger.info("Read %d entries from legacy secrets.db", len(secrets_data))
            except Exception as e:
                logger.warning("Failed to read legacy secrets.db: %s", e)

        # 3. Merge: defaults ← yaml ← secrets
        defaults = _build_default_config()
        merged = self._deep_merge(defaults, yaml_data)

        # Flatten and insert YAML/default data
        pairs = self._flatten_dict("", merged)
        now = time.time()
        with sqlite3.connect(self._db_path) as conn:
            for key, value in pairs:
                sensitive = 1 if self.is_sensitive(key) else 0
                conn.execute(
                    "INSERT OR REPLACE INTO config (key, value, sensitive, updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    (key, json.dumps(value), sensitive, now),
                )
                migrated_count += 1

            # Insert secrets (override YAML values for same keys)
            for key, value in secrets_data.items():
                sensitive = 1 if self.is_sensitive(key) else 0
                conn.execute(
                    "INSERT OR REPLACE INTO config (key, value, sensitive, updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    (key, json.dumps(value), sensitive, now),
                )
                migrated_count += 1

            conn.commit()

        logger.info("Migrated %d config entries to unified config.db", migrated_count)

        # 4. Backup YAML
        if yaml_path.exists():
            backup_path = yaml_path.with_suffix(".yaml.bak")
            try:
                yaml_path.rename(backup_path)
                logger.info("Renamed %s → %s", yaml_path, backup_path)
            except Exception as e:
                logger.warning("Failed to rename legacy YAML: %s", e)

    # ------------------------------------------------------------------
    # Backward compat aliases
    # ------------------------------------------------------------------

    def load(self) -> Dict[str, Any]:
        """Backward compat — returns all config (no-op reload for SQLite)."""
        return self.get_all()

    def save(self) -> None:
        """Backward compat — no-op, SQLite auto-persists."""
        pass

    def update(self, updates: Dict[str, Any]) -> None:
        """Merge a dict of updates into config."""
        pairs = self._flatten_dict("", updates)
        for key, value in pairs:
            self.set(key, value)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    @staticmethod
    def _deep_merge(base: dict, updates: dict) -> dict:
        result = base.copy()
        for key, value in updates.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = ConfigStore._deep_merge(result[key], value)
            else:
                result[key] = value
        return result

    def _publish_config_change(self, key: str, value: Any) -> None:
        if not self._event_bus:
            return
        try:
            from agent.services.core.event_bus import Event
            asyncio.create_task(self._event_bus.publish(Event(
                type="config-change",
                data={"key": key, "value": value if not self.is_sensitive(key) else "***"}
            )))
        except Exception:
            pass
