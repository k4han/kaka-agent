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
    """Test using lists with set and get."""
    data = [{"id": 1}, {"id": 2}]
    secret_store.set("test.list", data)

    result = secret_store.get("test.list")
    assert result == data
    assert isinstance(result, list)

    # Test empty default
    assert secret_store.get("non.existent", []) == []


def test_data_persistence(secret_store):
    """Test data persists after closing connection."""
    secret_store.set("persist.key", "persistent")

    # Re-open with same path
    new_store = SecretStore(db_path=secret_store.db_path)
    assert new_store.get("persist.key") == "persistent"


def test_migration(secret_store):
    """Test migration from ConfigStore."""
    # Setup mock migrate_data
    migrate_data = {
        "auth": {"jwt_secret": "old_secret"},
        "paired_channels": {"telegram": [{"id": 1}]}
    }
    
    mock_saver = MagicMock()

    # Run migration explicitly passing data and saver
    secret_store.start(migrate_data=migrate_data, config_saver=mock_saver)

    # Check if migrated
    assert secret_store.get("auth.jwt_secret") == "old_secret"
    # Check if paired_channels logic works (it iterates over keys in paired_channels dict)
    # The code does:
    # full_config = config_store.get_all()
    # paired_channels = full_config.get("paired_channels", {})
    # for channel in paired_channels: sensitive_keys.append(f"paired_channels.{channel}")

    # So "paired_channels.telegram" should be migrated
    assert secret_store.get("paired_channels.telegram") == [{"id": 1}]

    # Verify saver was called
    mock_saver.assert_called_once()
