
import bcrypt
from agent.services.secret_store import get_secret_store

s = get_secret_store()
# Reset password to "admin"
hashed = bcrypt.hashpw(b"admin", bcrypt.gensalt()).decode()
s.set("auth.password_hash", hashed)
s.set("auth.first_login", True)
print("Password reset to 'admin'")
