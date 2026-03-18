"""Unit tests for ConfigStore (replacement for old SecretStore tests).

Validates that the unified ConfigStore handles sensitive data correctly.
"""

import os
import tempfile

import pytest

from agent.services.core.config_store import ConfigStore


@pytest.fixture
def config_store():
    """Create a temporary ConfigStore."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name

    store = ConfigStore(db_path=db_path)
    yield store

    try:
        os.remove(db_path)
    except OSError:
        pass


def test_crud_operations(config_store):
    """Test Create, Read, Update, Delete."""
    # Set
    config_store.set("test.key", "secret_value")
    config_store.set("test.int", 123)
    config_store.set("test.dict", {"a": 1})

    # Get
    assert config_store.get("test.key") == "secret_value"
    assert config_store.get("test.int") == 123
    assert config_store.get("test.dict") == {"a": 1}
    assert config_store.get("non.existent") is None
    assert config_store.get("non.existent", "default") == "default"

    # Update
    config_store.set("test.key", "new_value")
    assert config_store.get("test.key") == "new_value"

    # Delete
    config_store.delete("test.key")
    assert config_store.get("test.key") is None


def test_list_operations(config_store):
    """Test using lists with set and get."""
    data = [{"id": 1}, {"id": 2}]
    config_store.set("test.list", data)

    result = config_store.get("test.list")
    assert result == data
    assert isinstance(result, list)

    # Test empty default
    assert config_store.get("non.existent", []) == []


def test_data_persistence(config_store):
    """Test data persists after closing connection."""
    config_store.set("persist.key", "persistent")

    # Re-open with same path
    new_store = ConfigStore(db_path=config_store._db_path)
    assert new_store.get("persist.key") == "persistent"


def test_sensitive_detection(config_store):
    """Test that sensitive keys are properly detected."""
    assert config_store.is_sensitive("auth.jwt_secret") is True
    assert config_store.is_sensitive("bots.telegram.token") is True
    assert config_store.is_sensitive("agent.providers.zai.api_key") is True
    assert config_store.is_sensitive("paired_channels.telegram") is True
    assert config_store.is_sensitive("agent.default_model") is False
    assert config_store.is_sensitive("dashboard.host") is False


def test_get_all_masks_sensitive(config_store):
    """Test that get_all() masks sensitive values."""
    config_store.set("auth.jwt_secret", "super-secret")
    config_store.set("dashboard.host", "localhost")

    result = config_store.get_all()
    assert result["auth"]["jwt_secret"] == "***"
    assert result["dashboard"]["host"] == "localhost"


def test_section_operations(config_store):
    """Test section get/set."""
    config_store.set("agent.providers", {
        "zai": {"type": "builtin", "models": ["glm-4.7-flash"]},
        "google": {"type": "builtin", "models": ["gemini-2.5-flash"]},
    })

    section = config_store.get("agent.providers")
    assert "zai" in section
    assert "google" in section
    assert section["zai"]["models"] == ["glm-4.7-flash"]

    # Individual key should work too
    assert config_store.get("agent.providers.zai.type") == "builtin"
