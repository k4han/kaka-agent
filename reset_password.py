
import sqlite3

import bcrypt

from agent.config import settings

db_path = settings.secret_store_sqlite_path
hashed = bcrypt.hashpw(b"admin", bcrypt.gensalt()).decode()

try:
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "UPDATE users SET password_hash = ?, must_change_password = 1 WHERE username = 'admin'",
            (hashed,)
        )
        if conn.total_changes > 0:
            print("Password reset to 'admin' cho user admin")
        else:
            print("Không tìm thấy user admin. Hãy chạy app ít nhất 1 lần để hệ thống tự tạo.")
except Exception as e:
    print(f"Error: {e}")

