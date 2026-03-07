"""Service Registry — Centralized singleton management for all services.

Thay thế các global variable + get_xxx() functions riêng lẻ ở mỗi service
bằng một registry duy nhất. Backward-compatible: các service files vẫn export
get_xxx() wrapper function.

Usage:
    from agent.services.registry import ServiceRegistry

    # Get instance (create new if not exists)
    config_store = ServiceRegistry.get(ConfigStore)

    # Register custom instance (testing, DI)
    ServiceRegistry.register(ConfigStore, mock_store)

    # SecretStore
    from agent.services.secret_store import SecretStore
    mock_secrets = SecretStore(db_path=":memory:")
    ServiceRegistry.register(SecretStore, mock_secrets)

    # Reset all (testing)
    ServiceRegistry.reset()
"""

import logging
from typing import Any, Type, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")


class ServiceRegistry:
    """Central registry for service singletons.

    - Lazy initialization: instance only created when needed
    - Testable: reset() clears all, register() inject mock
    - Type-safe: get() returns correct type
    """

    _instances: dict[type, Any] = {}

    @classmethod
    def get(cls, service_type: Type[T]) -> T:
        """Get registered singleton instance.

        Args:
            service_type: Class type to get instance for

        Returns:
            Singleton instance

        Raises:
            RuntimeError: If service not initialized and registered.
        """
        if service_type not in cls._instances:
            raise RuntimeError(f"Service '{service_type.__name__}' is not initialized. Call container.init_services() first.")
        return cls._instances[service_type]

    @classmethod
    def register(cls, service_type: type, instance: Any) -> None:
        """Register specific instance (for testing/DI).

        Args:
            service_type: Class type
            instance: Pre-created instance
        """
        cls._instances[service_type] = instance


    @classmethod
    def reset(cls) -> None:
        """Clear all instances. Used for testing."""
        cls._instances.clear()

    @classmethod
    def has(cls, service_type: type) -> bool:
        """Check if service has been initialized."""
        return service_type in cls._instances
