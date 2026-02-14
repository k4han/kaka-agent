"""Unit tests for SecretStore."""

import os
import tempfile
from unittest.mock import MagicMock, patch

import pytest

from agent.services.secret_store import SecretStore


@pytest.fixture
def secret_store():
    """Create a temporary SecretStore."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name

    store = SecretStore(db_path=db_path)
    yield store

    # Cleanup
    try:
        os.remove(db_path)
    except OSError:
        pass


def test_crud_operations(secret_store):
    """Test Create, Read, Update, Delete."""
    # Set
    secret_store.set("test.key", "secret_value")
    secret_store.set("test.int", 123)
    secret_store.set("test.dict", {"a": 1})

    # Get
    assert secret_store.get("test.key") == "secret_value"
    assert secret_store.get("test.int") == 123
    assert secret_store.get("test.dict") == {"a": 1}
    assert secret_store.get("non.existent") is None
    assert secret_store.get("non.existent", "default") == "default"

    # Update
    secret_store.set("test.key", "new_value")
    assert secret_store.get("test.key") == "new_value"

    # Delete
    secret_store.delete("test.key")
    assert secret_store.get("test.key") is None


def test_list_operations(secret_store):
    """Test get_list and set_list helpers."""
    data = [{"id": 1}, {"id": 2}]
    secret_store.set_list("test.list", data)

    result = secret_store.get_list("test.list")
    assert result == data
    assert isinstance(result, list)

    # Test empty default
    assert secret_store.get_list("non.existent") == []


def test_data_persistence(secret_store):
    """Test data persists after closing connection."""
    secret_store.set("persist.key", "persistent")

    # Re-open with same path
    new_store = SecretStore(db_path=secret_store.db_path)
    assert new_store.get("persist.key") == "persistent"


@patch("agent.services.secret_store.get_config_store")
def test_migration(mock_get_config_store, secret_store):
    """Test migration from ConfigStore."""
    # Setup mock ConfigStore
    mock_config = MagicMock()
    mock_config.get_all.return_value = {
        "auth": {"jwt_secret": "old_secret"},
        "paired_channels": {"telegram": [{"id": 1}]}
    }

    def side_effect_get(key, default=None):
        if key == "auth.jwt_secret":
            return "old_secret"
        if key == "paired_channels.telegram":
            return [{"id": 1}]
        return default

    mock_config.get.side_effect = side_effect_get
    mock_get_config_store.return_value = mock_config

    # Run migration
    secret_store.start()

    # Check if migrated
    assert secret_store.get("auth.jwt_secret") == "old_secret"
    # Check if paired_channels logic works (it iterates over keys in paired_channels dict)
    # The code does:
    # full_config = config_store.get_all()
    # paired_channels = full_config.get("paired_channels", {})
    # for channel in paired_channels: sensitive_keys.append(f"paired_channels.{channel}")

    # So "paired_channels.telegram" should be migrated
    assert secret_store.get_list("paired_channels.telegram") == [{"id": 1}]

    # Verify values removed from ConfigStore (mock called with empty)
    # Call args list check
    # We expect set("auth.jwt_secret", "") and set("paired_channels.telegram", [])

    # Check calls
    calls = mock_config.set.call_args_list
    assert any(c[0][0] == "auth.jwt_secret" for c in calls)
    assert any(c[0][0] == "paired_channels.telegram" for c in calls)
