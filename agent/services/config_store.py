"""Config Store - Manages configuration storage for bots and dashboard.

Default values được lấy từ agent.config.settings (single source of truth).
User customize qua ~/.kaka-agent/config.yaml.
"""

import asyncio
import copy
import logging
from pathlib import Path
from typing import Any, Dict, Optional

import yaml

logger = logging.getLogger(__name__)


def _build_default_config() -> Dict[str, Any]:
    """Build DEFAULT_CONFIG từ settings — không hardcode defaults ở đây."""
    from agent.config import settings

    return {
        "agent": {

            "default_model": settings.default_model,
            "recursion_limit": settings.recursion_limit,
        },
        "bots": settings.bots.model_dump(),
        "dashboard": settings.dashboard.model_dump(),
    }


class ConfigStore:
    """Stores and manages configuration in YAML format.

    Config is stored at ~/.kaka-agent/config.yaml.
    Default values are derived from agent.config.settings.
    """

    def __init__(self, config_dir: Optional[str] = None, event_bus=None):
        """Initialize ConfigStore.
        
        Args:
            config_dir: Custom config directory. Defaults to ~/.kaka-agent/
            event_bus: Optional EventBus instance for publishing changes
        """
        if config_dir:
            self.config_dir = Path(config_dir)
        else:
            self.config_dir = Path.home() / ".kaka-agent"

        self.config_file = self.config_dir / "config.yaml"
        self._config: Dict[str, Any] = {}
        self._event_bus = event_bus
        self._secret_store = None  # Late-bound via set_secret_store()
        self._default_config = _build_default_config()
        self._ensure_config_exists()
        self._load_yaml()

    def _ensure_config_exists(self) -> None:
        """Create config directory and file if they don't exist."""
        self.config_dir.mkdir(parents=True, exist_ok=True)

        if not self.config_file.exists():
            self._config = self._default_config.copy()
            self.save()

    def set_secret_store(self, secret_store) -> None:
        """Late-bind SecretStore to break circular dependency.
        
        Called by container.py after both ConfigStore and SecretStore are created.
        """
        self._secret_store = secret_store

    def _load_yaml(self) -> None:
        """Load YAML config from file (no SecretStore dependency)."""
        try:
            with open(self.config_file, "r", encoding="utf-8") as f:
                self._config = yaml.safe_load(f) or {}
        except Exception:
            self._config = self._default_config.copy()
        self._config = self._deep_merge(self._default_config, self._config)

    def load(self) -> Dict[str, Any]:
        """Load configuration from file and merge secrets if available.
        
        Returns:
            Configuration dictionary
        """
        self._load_yaml()

        # Merge secrets from SecretStore if available
        if self._secret_store:
            try:
                secrets = self._secret_store.get_all()
                for key, value in secrets.items():
                    self._update_in_memory(key, value)
            except Exception as e:
                logger.warning(f"Failed to load secrets into ConfigStore: {e}")

        return self._config

    def save(self) -> None:
        """Save configuration to file, excluding sensitive data."""
        try:
            # Create deep copy to avoid modifying in-memory config
            config_to_save = copy.deepcopy(self._config)

            # Strip sensitive data if SecretStore is available
            if self._secret_store:
                self._strip_sensitive_data(config_to_save, "", self._secret_store)

            with open(self.config_file, "w", encoding="utf-8") as f:
                yaml.dump(config_to_save, f, default_flow_style=False, allow_unicode=True)
        except Exception as e:
            logger.error(f"Failed to save config: {e}")

    def get(self, key: str, default: Any = None) -> Any:
        """Get a configuration value using dot notation.
        Nếu không có trong yaml và secret, sẽ tự động tra cứu fallback từ settings.
        
        Args:
            key: Key in dot notation (e.g., 'bots.telegram.token')
            default: Custom default override (hiếm khi dùng)
            
        Returns:
            Configuration value
        """
        keys = key.split(".")
        value = self._config

        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                value = None
                break

        # Override by settings dynamically if not exist in yaml/secrets
        if value is None:
            # Tra cứu trên settings
            from agent.config import settings
            val_from_settings = settings
            try:
                for k in keys:
                    if hasattr(val_from_settings, k):
                        val_from_settings = getattr(val_from_settings, k)
                    elif isinstance(val_from_settings, dict) and k in val_from_settings:
                        val_from_settings = val_from_settings[k]
                    else:
                        raise AttributeError
                return val_from_settings
            except AttributeError:
                pass
                
            return default

        return value

    def set(self, key: str, value: Any) -> None:
        """Set a configuration value using dot notation.
        
        Args:
            key: Key in dot notation
            value: Value to set
        """
        # Check if sensitive (delegate to SecretStore if available)
        if self._secret_store:
            try:
                if self._secret_store.is_sensitive(key):
                    # Save to SecretStore ONLY
                    self._secret_store.set(key, value)

                    # Update in-memory config so app sees it immediately
                    self._update_in_memory(key, value)

                    # Trigger save to ensure it is REMOVED from YAML if it was there
                    self.save()

                    self._publish_config_change(key, value)
                    return
            except Exception as e:
                logger.error(f"Error handling sensitive config '{key}': {e}")

        self._update_in_memory(key, value)
        self.save()

        # Publish config change event
        self._publish_config_change(key, value)

    def _publish_config_change(self, key: str, value: Any) -> None:
        """Publish config change event to EventBus (fire-and-forget)."""
        if not self._event_bus:
            return
        try:
            from agent.services.event_bus import Event
            asyncio.create_task(self._event_bus.publish(Event(
                type="config-change",
                data={"key": key, "value": value}
            )))
        except Exception:
            pass  # EventBus failure should not break config save

    def get_all(self) -> Dict[str, Any]:
        """Get entire configuration.
        
        Returns:
            Complete configuration dictionary
        """
        return self._config.copy()

    def update(self, updates: Dict[str, Any]) -> None:
        """Update configuration with a dictionary.
        
        Args:
            updates: Dictionary of updates to apply
        """
        self._config = self._deep_merge(self._config, updates)
        self.save()

    @staticmethod
    def _deep_merge(base: Dict, updates: Dict) -> Dict:
        """Deep merge two dictionaries.
        
        Args:
            base: Base dictionary
            updates: Updates to apply
            
        Returns:
            Merged dictionary
        """
        result = base.copy()

        for key, value in updates.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = ConfigStore._deep_merge(result[key], value)
            else:
                result[key] = value

        return result

    def _update_in_memory(self, key: str, value: Any) -> None:
        """Update value in in-memory config dictionary."""
        keys = key.split(".")
        config = self._config

        for k in keys[:-1]:
            if k not in config:
                config[k] = {}
                # If we encounter a non-dict where we need a dict, we overwrite it?
                # Or if it's strictly typed? ConfigStore is loose.
                if not isinstance(config[k], dict):
                     config[k] = {}
            config = config[k]

        config[keys[-1]] = value

    def _strip_sensitive_data(self, config: Dict, current_path: str, secret_store) -> None:
        """Recursively strip sensitive data from config dictionary."""
        keys_to_remove = []
        for key, value in config.items():
            full_key = f"{current_path}.{key}" if current_path else key

            if secret_store.is_sensitive(full_key):
                keys_to_remove.append(key)
            elif isinstance(value, dict):
                self._strip_sensitive_data(value, full_key, secret_store)

        for key in keys_to_remove:
            del config[key]


# ── Singleton (via ServiceRegistry) ──────────────────────────


def get_config_store() -> ConfigStore:
    """Get the singleton ConfigStore instance.
    
    Returns:
        ConfigStore instance
    """
    from agent.services.registry import ServiceRegistry
    return ServiceRegistry.get(ConfigStore)
