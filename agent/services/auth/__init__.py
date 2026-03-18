"""Auth services - authentication and user management.

This module contains auth-related services:
- AuthService: JWT authentication management
- UserStore: User storage and password management
"""

__all__ = [
    "AuthService",
    "UserStore",
]

# Lazy imports to avoid circular dependencies
def __getattr__(name):
    if name == "AuthService":
        from agent.services.auth.auth import AuthService
        return AuthService
    if name == "UserStore":
        from agent.services.auth.user_store import UserStore
        return UserStore
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
