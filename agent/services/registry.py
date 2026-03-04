"""Service Registry — Centralized singleton management for all services.

Thay thế các global variable + get_xxx() functions riêng lẻ ở mỗi service
bằng một registry duy nhất. Backward-compatible: các service files vẫn export
get_xxx() wrapper function.

Usage:
    from agent.services.registry import ServiceRegistry
    
    # Get instance (tạo mới nếu chưa có)
    config_store = ServiceRegistry.get(ConfigStore)
    
    # Register custom instance (testing, DI)
    ServiceRegistry.register(ConfigStore, mock_store)
    
    # SecretStore
    from agent.services.secret_store import SecretStore
    mock_secrets = SecretStore(db_path=":memory:")
    ServiceRegistry.register(SecretStore, mock_secrets)
    
    # Reset tất cả (testing)
    ServiceRegistry.reset()
"""

import logging
from typing import Any, Type, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")


class ServiceRegistry:
    """Central registry for service singletons.
    
    - Lazy initialization: instance chỉ tạo khi cần
    - Testable: reset() xóa tất cả, register() inject mock
    - Type-safe: get() trả về đúng type
    """

    _instances: dict[type, Any] = {}

    @classmethod
    def get(cls, service_type: Type[T]) -> T:
        """Lấy singleton instance đã được đăng ký.
        
        Args:
            service_type: Class type cần lấy instance
            
        Returns:
            Singleton instance
            
        Raises:
            RuntimeError: Nếu service chưa được khởi tạo và đăng ký.
        """
        if service_type not in cls._instances:
            raise RuntimeError(f"Service '{service_type.__name__}' is not initialized. Call container.init_services() first.")
        return cls._instances[service_type]

    @classmethod
    def register(cls, service_type: type, instance: Any) -> None:
        """Đăng ký instance cụ thể (dùng cho testing/DI).
        
        Args:
            service_type: Class type
            instance: Instance đã tạo sẵn
        """
        cls._instances[service_type] = instance


    @classmethod
    def reset(cls) -> None:
        """Xóa tất cả instances. Dùng cho testing."""
        cls._instances.clear()

    @classmethod
    def has(cls, service_type: type) -> bool:
        """Kiểm tra service đã được khởi tạo chưa."""
        return service_type in cls._instances
