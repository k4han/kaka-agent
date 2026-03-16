"""Tests for ServiceProvider — instance-based dependency container."""

import pytest

from agent.services.provider import ServiceProvider, services


class _ServiceA:
    pass


class _ServiceB:
    def __init__(self, value: str):
        self.value = value


def test_register_and_get():
    """register + get returns the same instance."""
    provider = ServiceProvider()
    instance = _ServiceA()
    provider.register(_ServiceA, instance)
    assert provider.get(_ServiceA) is instance


def test_get_raises_runtime_error_when_not_registered():
    """get raises RuntimeError when service not registered."""
    provider = ServiceProvider()
    with pytest.raises(RuntimeError, match="_ServiceA"):
        provider.get(_ServiceA)


def test_has_returns_true_when_registered():
    """has returns True after register."""
    provider = ServiceProvider()
    provider.register(_ServiceA, _ServiceA())
    assert provider.has(_ServiceA) is True


def test_has_returns_false_when_not_registered():
    """has returns False before register."""
    provider = ServiceProvider()
    assert provider.has(_ServiceA) is False


def test_reset_clears_all():
    """reset clears all registered services."""
    provider = ServiceProvider()
    provider.register(_ServiceA, _ServiceA())
    provider.register(_ServiceB, _ServiceB("hello"))
    provider.reset()
    assert provider.has(_ServiceA) is False
    assert provider.has(_ServiceB) is False


def test_multiple_instances_are_independent():
    """Two ServiceProvider instances do not share state."""
    p1 = ServiceProvider()
    p2 = ServiceProvider()
    instance = _ServiceA()
    p1.register(_ServiceA, instance)

    assert p1.has(_ServiceA) is True
    assert p2.has(_ServiceA) is False

    with pytest.raises(RuntimeError):
        p2.get(_ServiceA)


def test_register_overwrites_existing():
    """Registering again overwrites the previous instance."""
    provider = ServiceProvider()
    first = _ServiceA()
    second = _ServiceA()
    provider.register(_ServiceA, first)
    provider.register(_ServiceA, second)
    assert provider.get(_ServiceA) is second


def test_module_level_services_instance_exists():
    """The module-level `services` instance is a ServiceProvider."""
    assert isinstance(services, ServiceProvider)
