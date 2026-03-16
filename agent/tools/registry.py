"""Tool Registry — Lazy-loading toolkit management.

Provides centralized toolkit registration with lazy instantiation.
Toolkits are only created when their tools are first requested.
"""

import logging
from typing import Any, Dict, List, Optional, Type

logger = logging.getLogger(__name__)


class BaseToolkit:
    """Abstract base for all toolkits. Subclasses must implement get_tools()."""

    def get_tools(self) -> list:
        raise NotImplementedError


class ToolRegistry:
    """Registry for toolkits with lazy instantiation.
    
    Toolkits are registered as classes (not instances). They are only
    instantiated when get_tools() is called for the first time.
    """

    def __init__(self):
        self._toolkit_classes: Dict[str, Type] = {}
        self._toolkit_kwargs: Dict[str, Dict[str, Any]] = {}
        self._instances: Dict[str, Any] = {}

    def register(self, name: str, toolkit_class: Type, **default_kwargs) -> None:
        """Register a toolkit class for lazy instantiation.
        
        Args:
            name: Unique toolkit name (e.g., "file", "bash", "web")
            toolkit_class: The toolkit class (not instance)
            **default_kwargs: Default constructor arguments
        """
        self._toolkit_classes[name] = toolkit_class
        self._toolkit_kwargs[name] = default_kwargs

    def get_instance(self, name: str, **override_kwargs) -> Any:
        """Get or create toolkit instance.
        
        Args:
            name: Toolkit name
            **override_kwargs: Override default constructor arguments
        """
        if name not in self._toolkit_classes:
            raise KeyError(f"Toolkit '{name}' not registered")
        
        if name not in self._instances:
            kwargs = {**self._toolkit_kwargs.get(name, {}), **override_kwargs}
            try:
                self._instances[name] = self._toolkit_classes[name](**kwargs)
            except Exception as e:
                logger.warning("Failed to instantiate toolkit '%s': %s", name, e)
                return None
        return self._instances[name]

    def get_tools(self, names: Optional[List[str]] = None, **override_kwargs) -> list:
        """Get tools from specified toolkits (or all if names=None).
        
        Args:
            names: List of toolkit names to load. None = all registered.
            **override_kwargs: Passed to toolkit constructors.
        
        Returns:
            Flat list of all tools from requested toolkits.
        """
        if names is None:
            names = list(self._toolkit_classes.keys())
        
        tools = []
        for name in names:
            if name not in self._toolkit_classes:
                logger.warning("Toolkit '%s' not registered, skipping", name)
                continue
            instance = self.get_instance(name, **override_kwargs)
            if instance is not None:
                try:
                    tools.extend(instance.get_tools())
                except Exception as e:
                    logger.warning("Failed to get tools from '%s': %s", name, e)
        return tools

    def get_tool_names(self, names: Optional[List[str]] = None, **override_kwargs) -> List[str]:
        """Get names of all available tools from specified toolkits."""
        tools = self.get_tools(names, **override_kwargs)
        return [t.name for t in tools]

    @property
    def registered_toolkits(self) -> List[str]:
        """List all registered toolkit names."""
        return list(self._toolkit_classes.keys())

    def reset(self) -> None:
        """Clear all instances (for testing). Keeps registrations."""
        self._instances.clear()

    def clear(self) -> None:
        """Clear everything (for testing)."""
        self._toolkit_classes.clear()
        self._toolkit_kwargs.clear()
        self._instances.clear()
