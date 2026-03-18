"""Bot Registry — Registration and factory management for messenger bots."""

import importlib
import inspect
import logging
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger(__name__)

# Known bot factories mapping
KNOWN_FACTORIES: Dict[str, str] = {
    "telegram": "agent.interfaces.messenger.telegram",
    "discord": "agent.interfaces.messenger.discord",
}


class BotRegistry:
    """Manages bot factory registration and instantiation."""

    def __init__(self):
        self._factories: Dict[str, Callable] = {}
        self._configs: Dict[str, Dict] = {}
        self._instances: Dict[str, Any] = {}

    def register(
        self,
        name: str,
        factory: Callable,
        **config,
    ) -> None:
        """Register a bot factory with configuration."""
        self._factories[name] = factory
        self._configs[name] = config
        logger.info("Registered bot: %s", name)

    def is_registered(self, name: str) -> bool:
        """Check if a bot is registered."""
        return name in self._factories

    def get_instance(self, name: str, **inject_kwargs) -> Any:
        """Get or create bot instance."""
        if name not in self._instances:
            if name not in self._factories:
                raise ValueError(f"Bot '{name}' is not registered")
            factory = self._factories[name]
            config = dict(self._configs[name])

            # Inject kwargs if factory supports them
            sig = inspect.signature(factory)
            for key, value in inject_kwargs.items():
                if key in sig.parameters and value is not None:
                    config[key] = value

            self._instances[name] = factory(**config)
            logger.info("Bot '%s' instantiated", name)
        return self._instances[name]

    def list_names(self) -> list:
        """List all registered bot names."""
        return list(self._factories.keys())

    @property
    def instances(self) -> Dict[str, Any]:
        """Access the instances dict directly (allows .clear() and mutation)."""
        return self._instances

    @staticmethod
    def resolve_factory(name: str, factory: Optional[Callable] = None) -> Callable:
        """Resolve bot factory from explicit callable or known factories."""
        if factory is not None:
            return factory
        if name not in KNOWN_FACTORIES:
            raise ValueError(f"Unknown bot type: {name}")
        module = importlib.import_module(KNOWN_FACTORIES[name])
        factory_name = f"create_{name}_bot"
        return getattr(module, factory_name)

    @staticmethod
    def register_factory_path(name: str, module_path: str) -> None:
        """Register a new factory module path dynamically."""
        KNOWN_FACTORIES[name] = module_path
        logger.info("Dynamically registered module path for %s: %s", name, module_path)
