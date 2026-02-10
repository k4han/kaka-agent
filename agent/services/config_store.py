"""Config Store - Manages configuration storage for bots and dashboard.

Default values được lấy từ agent.config.settings (single source of truth).
User customize qua ~/.kaka-agent/config.yaml.
"""

from pathlib import Path
from typing import Any, Dict, Optional

import yaml


def _build_default_config() -> Dict[str, Any]:
    """Build DEFAULT_CONFIG từ settings — không hardcode defaults ở đây."""
    from agent.config import settings

    return {
        "agent": {
            "default_provider": settings.default_provider,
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

    def __init__(self, config_dir: Optional[str] = None):
        """Initialize ConfigStore.
        
        Args:
            config_dir: Custom config directory. Defaults to ~/.kaka-agent/
        """
        if config_dir:
            self.config_dir = Path(config_dir)
        else:
            self.config_dir = Path.home() / ".kaka-agent"

        self.config_file = self.config_dir / "config.yaml"
        self._config: Dict[str, Any] = {}
        self._default_config = _build_default_config()
        self._ensure_config_exists()
        self.load()

    def _ensure_config_exists(self) -> None:
        """Create config directory and file if they don't exist."""
        self.config_dir.mkdir(parents=True, exist_ok=True)

        if not self.config_file.exists():
            self._config = self._default_config.copy()
            self.save()

    def load(self) -> Dict[str, Any]:
        """Load configuration from file.
        
        Returns:
            Configuration dictionary
        """
        try:
            with open(self.config_file, "r", encoding="utf-8") as f:
                self._config = yaml.safe_load(f) or {}
        except Exception:
            self._config = self._default_config.copy()

        # Merge with defaults to ensure all keys exist
        self._config = self._deep_merge(self._default_config, self._config)
        return self._config

    def save(self) -> None:
        """Save configuration to file."""
        with open(self.config_file, "w", encoding="utf-8") as f:
            yaml.dump(self._config, f, default_flow_style=False, allow_unicode=True)

    def get(self, key: str, default: Any = None) -> Any:
        """Get a configuration value using dot notation.
        
        Args:
            key: Key in dot notation (e.g., 'bots.telegram.token')
            default: Default value if key not found
            
        Returns:
            Configuration value
        """
        keys = key.split(".")
        value = self._config

        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                return default

        return value

    def set(self, key: str, value: Any) -> None:
        """Set a configuration value using dot notation.
        
        Args:
            key: Key in dot notation
            value: Value to set
        """
        keys = key.split(".")
        config = self._config

        for k in keys[:-1]:
            if k not in config:
                config[k] = {}
            config = config[k]

        config[keys[-1]] = value
        self.save()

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


# Singleton instance
_config_store: Optional[ConfigStore] = None


def get_config_store() -> ConfigStore:
    """Get the singleton ConfigStore instance.
    
    Returns:
        ConfigStore instance
    """
    global _config_store
    if _config_store is None:
        _config_store = ConfigStore()
    return _config_store
