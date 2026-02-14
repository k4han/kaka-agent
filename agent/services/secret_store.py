"""Secret Store - Manages sensitive configuration using SQLite.

Stores sensitive data (tokens, passwords, secrets) in a local SQLite database
instead of plaintext YAML files. Includes auto-migration from config.yaml.
"""

import json
import logging
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from agent.config import settings
from agent.services.config_store import get_config_store

logger = logging.getLogger(__name__)


class SecretStore:
    """Storage for sensitive data using SQLite."""

    def __init__(self, db_path: Optional[str] = None):
        """Initialize SecretStore.
        
        Args:
            db_path: Path to SQLite database file. Defaults to settings.secret_store_sqlite_path.
        """
        self.db_path = db_path or settings.secret_store_sqlite_path
        self._ensure_db()

    def _ensure_db(self) -> None:
        """Create database and tables if not exist."""
        # Ensure directory exists
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS secrets (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )
            conn.commit()

    def start(self) -> None:
        """Analyze and migrate secrets from config.yaml if needed."""
        self._migrate_from_config_store()

    def _migrate_from_config_store(self) -> None:
        """Migrate sensitive data from ConfigStore (YAML) to SecretStore (SQLite)."""
        config_store = get_config_store()

        # List of sensitive keys to migrate
        sensitive_keys = [
            "auth.jwt_secret",
            "auth.password_hash",
            "auth.first_login",
            "bots.telegram.token",
            "bots.discord.token",
        ]

        # Also migrate paired_channels.*
        # Need to find all paired_channels keys
        full_config = config_store.get_all()
        paired_channels = full_config.get("paired_channels", {})
        if isinstance(paired_channels, dict):
            for channel in paired_channels:
                sensitive_keys.append(f"paired_channels.{channel}")

        migrated_count = 0

        for key in sensitive_keys:
            # Check if exists in ConfigStore
            value = config_store.get(key)
            if value is not None and value != "":
                # Check if already in SecretStore (don't overwrite unless force?
                # For now: if SecretStore has it, assume it's newer/correct.
                # BUT: during migration, we want to move from YAML to DB.
                # If DB is empty, this is first run.

                # We overwrite DB if YAML has value, assuming transition period.
                # Optionally, we could check if DB has value and skip.
                # Let's check if DB has value first.
                if self.get(key) is None:
                    logger.info(f"Migrating sensitive key '{key}' to SecretStore")
                    self.set(key, value)
                    migrated_count += 1

        if migrated_count > 0:
            logger.info(f"Migrated {migrated_count} sensitive items to SecretStore")
            # Save ConfigStore to trigger stripping of sensitive keys from YAML
            config_store.save()

    def get(self, key: str, default: Any = None) -> Any:
        """Get secret value.
        
        Args:
            key: Secret key (e.g. 'auth.jwt_secret')
            default: Default value if not found
            
        Returns:
            Value (parsed JSON) or default
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.execute(
                    "SELECT value FROM secrets WHERE key = ?", (key,)
                )
                row = cursor.fetchone()
                if row:
                    return json.loads(row[0])
        except Exception as e:
            logger.error(f"Error reading secret '{key}': {e}")

        return default

    def set(self, key: str, value: Any) -> None:
        """Set secret value.
        
        Args:
            key: Secret key
            value: Value specific (will be JSON serialized)
        """
        json_val = json.dumps(value)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO secrets (key, value, updated_at)
                VALUES (?, ?, ?)
                """,
                (key, json_val, time.time()),
            )
            conn.commit()

    def delete(self, key: str) -> None:
        """Delete secret.
        
        Args:
            key: Secret key to delete
        """
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM secrets WHERE key = ?", (key,))
            conn.commit()

    def get_list(self, key: str) -> List[Any]:
        """Get list value (helper wrapper)."""
        val = self.get(key, [])
        if not isinstance(val, list):
            return []
        return val

    def set_list(self, key: str, value: List[Any]) -> None:
        """Set list value (helper wrapper)."""
        self.set(key, value)

    def get_all(self) -> Dict[str, Any]:
        """Get all secrets as a dictionary.
        
        Returns:
            Dictionary of all secrets {key: value}
        """
        secrets = {}
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.execute("SELECT key, value FROM secrets")
                for key, value_json in cursor.fetchall():
                    try:
                        secrets[key] = json.loads(value_json)
                    except json.JSONDecodeError:
                        logger.warning(f"Failed to decode secret '{key}'")
        except Exception as e:
            logger.error(f"Error reading all secrets: {e}")
            
        return secrets

    def is_sensitive(self, key: str) -> bool:
        """Check if a configuration key is considered sensitive.
        
        Args:
            key: Configuration key to check
            
        Returns:
            True if key is sensitive, False otherwise
        """
        sensitive_patterns = [
            "auth.jwt_secret",
            "auth.password_hash",
            "auth.first_login",
            "token",
            "password",
            "secret",
            "key",
            "credentials",
        ]
        
        # Check specific full keys
        if key in [
            "auth.jwt_secret",
            "auth.password_hash", 
            "auth.first_login"
        ]:
            return True
            
        # Check partial matches for generic terms
        key_parts = key.lower().split('.')
        last_part = key_parts[-1]
        
        for pattern in sensitive_patterns:
            if pattern in last_part or pattern == last_part:
                return True
                
        # Check paired_channels wildcard
        if key.startswith("paired_channels."):
            return True
            
        return False


# ── Singleton ────────────────────────────────────────────────

def get_secret_store() -> SecretStore:
    """Get singleton SecretStore instance."""
    from agent.services.registry import ServiceRegistry
    # Initialize implementation if needed, but registry handles singleton
    return ServiceRegistry.get(SecretStore)
