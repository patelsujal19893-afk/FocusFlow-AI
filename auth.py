" ""Local student account handling for the FocusFlow AI coursework prototype."""
import hashlib
import hmac
import os
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path

AUTH_DB = Path(__file__).parent / "user_accounts.sqlite3"

@contextmanager
def _connect():
    """Open the accounts database and always close it afterwards (defect D1)."""
    conn = sqlite3.connect(AUTH_DB)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def _init_auth_db():
    with _connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

PBKDF2_ITERATIONS = 600_000        # current OWASP guidance for PBKDF2-HMAC-SHA256 (defect D5)
LEGACY_PBKDF2_ITERATIONS = 310_000  # value used before the upgrade


def _hash_password(password: str, salt: bytes, iterations: int = PBKDF2_ITERATIONS) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations).hex()

def create_account(name: str, email: str, password: str) -> dict:
    _init_auth_db()
    user_id = uuid.uuid4().hex
    salt = os.urandom(16)
    try:
        with _connect() as conn:
            conn.execute(
                "INSERT INTO users(id, name, email, password_hash, salt) VALUES (?, ?, ?, ?, ?)",
                (user_id, name.strip(), email.strip().lower(), _hash_password(password, salt), salt.hex()),
            )
    except sqlite3.IntegrityError:
        raise ValueError("An account with this email already exists.")
    return {"id": user_id, "name": name.strip(), "email": email.strip().lower()}

def authenticate(email: str, password: str):
    _init_auth_db()
    with _connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email.strip().lower(),)).fetchone()
    if not row:
        return None
    salt = bytes.fromhex(row["salt"])
    if not hmac.compare_digest(_hash_password(password, salt), row["password_hash"]):
        # Accounts created before the upgrade still use the old iteration count.
        legacy = _hash_password(password, salt, LEGACY_PBKDF2_ITERATIONS)
        if not hmac.compare_digest(legacy, row["password_hash"]):
            return None
        # Correct password: upgrade the stored hash to the stronger setting.
        with _connect() as conn:
            conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (_hash_password(password, salt), row["id"]))
    return {"id": row["id"], "name": row["name"], "email": row["email"]}

def get_profile(user_id: str):
    _init_auth_db()
    with _connect() as conn:
        row = conn.execute("SELECT id, name, email, created_at FROM users WHERE id = ?", (user_id,)).fetchone()
    return dict(row) if row else None
