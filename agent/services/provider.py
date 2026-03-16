"""Service Provider — Instance-based dependency container.

Replaces the class-level singleton ServiceRegistry with a module-level
instance for better testability and explicit dependency management.
"""

import logging
from typing import Any, Type, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")


class ServiceProvider:
    """Application-wide service container.

    Instance-based (not class-level dict) for testability.
    Module-level `services` instance is the application default.
    Tests create fresh instances.
    """

    def __init__(self):
        self._services: dict[type, Any] = {}

    def get(self, service_type: Type[T]) -> T:
        if service_type not in self._services:
            raise RuntimeError(
                f"Service '{service_type.__name__}' not registered. "
                "Call init_services() first."
            )
        return self._services[service_type]

    def register(self, service_type: type, instance: Any) -> None:
        self._services[service_type] = instance

    def has(self, service_type: type) -> bool:
        return service_type in self._services

    def reset(self) -> None:
        self._services.clear()


# Application-wide default instance
services = ServiceProvider()
