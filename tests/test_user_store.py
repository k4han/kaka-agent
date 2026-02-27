"""Unit tests for UserStore."""

import os
import sqlite3
import tempfile
import uuid
import pytest

from agent.services.user_store import UserStore


@pytest.fixture
def user_store():
    """Create a temporary UserStore."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name

    store = UserStore(db_path=db_path)
    yield store

    # Cleanup
    try:
        os.remove(db_path)
    except OSError:
        pass


def test_ensure_admin_empty(user_store):
    """Test generating default admin."""
    user_store.ensure_admin()
    admin = user_store.get_by_username("admin")
    assert admin is not None
    assert admin.role == "admin"
    assert admin.must_change_password is True
    
    # Should verify password
    verified = user_store.verify_password("admin", "admin")
    assert verified is not None
    assert verified.id == admin.id


def test_crud_operations(user_store):
    """Test Create, Read, Update, Delete for Users."""
    # Create
    user = user_store.create_user("testuser", "password123", role="user", display_name="Test User")
    assert user is not None
    assert user.username == "testuser"
    assert user.display_name == "Test User"
    
    # Can't create duplicate
    dup = user_store.create_user("testuser", "otherpass")
    assert dup is None

    # Get
    fetched = user_store.get_by_id(user.id)
    assert fetched.username == "testuser"
    
    fetched2 = user_store.get_by_username("testuser")
    assert fetched2.id == user.id

    # Verify Password
    assert user_store.verify_password("testuser", "wrongpass") is None
    assert user_store.verify_password("testuser", "password123") is not None

    # Update
    assert user_store.update_user(user.id, display_name="Updated Name") is True
    updated = user_store.get_by_id(user.id)
    assert updated.display_name == "Updated Name"

    # Delete
    assert user_store.delete_user(user.id) is True
    assert user_store.get_by_id(user.id) is None


def test_change_password(user_store):
    user = user_store.create_user("user2", "oldpass", must_change_password=True)
    assert user.must_change_password is True
    
    # Change pass workflow
    # wrong old pass
    assert user_store.change_password(user.id, "wrong", "newpass") is False
    # too short new pass (assume config min is 4)
    assert user_store.change_password(user.id, "oldpass", "12") is False
    
    # success
    assert user_store.change_password(user.id, "oldpass", "newpass123") is True
    
    # verify
    updated = user_store.get_by_id(user.id)
    assert updated.must_change_password is False
    assert user_store.verify_password("user2", "oldpass") is None
    assert user_store.verify_password("user2", "newpass123") is not None


def test_ensure_admin_migration(user_store):
    """Test migration from SecretStore auth params."""
    from agent.services.secret_store import SecretStore
    
    # simulate secret store
    s = SecretStore(db_path=user_store.db_path)
    import bcrypt
    s.set("auth.password_hash", bcrypt.hashpw(b"migratedadmin", bcrypt.gensalt()).decode())
    s.set("auth.first_login", False)
    
    user_store.ensure_admin(secret_store=s)
    
    # Should get admin user
    admin = user_store.get_by_username("admin")
    assert admin is not None
    assert admin.must_change_password is False
    
    # SecretStore keys should be deleted
    assert s.get("auth.password_hash") is None
    assert s.get("auth.first_login") is None
    
    # verifies migrated password
    assert user_store.verify_password("admin", "migratedadmin") is not None
