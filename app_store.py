"""Auxiliary app state for persistent sessions and saved chat history.

This creates a NEW app-state database (focusflow_appdata.sqlite3). It does not
open or modify the existing student task databases or user_accounts.sqlite3.
Only SHA-256 token verifiers are stored; raw browser session tokens are never
written to disk.
"""
from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

STORE_PATH = Path(os.getenv("FOCUSFLOW_APP_STORE", str(Path(__file__).resolve().parent / "focusflow_appdata.sqlite3")))


@contextmanager
def _connect():
    """Open the app-state database and always close it afterwards (defect D1)."""
    STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(STORE_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def init_store() -> None:
    """Create the separate app-state tables if this is a first run."""
    with _connect() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS persistent_sessions (
                token_hash TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                revoked_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_sessions_user ON persistent_sessions(user_id);
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT 'New conversation',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_conversations_user_updated
                ON conversations(user_id, updated_at DESC);
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('user','assistant')),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_messages_conversation
                ON chat_messages(conversation_id, id);
            """
        )


def create_persistent_session(user_id: str, lifetime_days: int = 30) -> str:
    """Create an opaque high-entropy token and persist only its verifier."""
    init_store()
    token = secrets.token_urlsafe(48)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = _now()
    expiry = now + timedelta(days=max(1, min(int(lifetime_days), 30)))
    with _connect() as conn:
        conn.execute(
            "INSERT INTO persistent_sessions(token_hash,user_id,created_at,last_seen_at,expires_at) VALUES(?,?,?,?,?)",
            (token_hash, str(user_id), _iso(now), _iso(now), _iso(expiry)),
        )
    return token


def get_persistent_session(token: str | None, idle_days: int = 14) -> str | None:
    """Validate a cookie token; return its user ID only while active."""
    if not token or not isinstance(token, str) or len(token) > 256:
        return None
    init_store()
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = _now()
    idle_cutoff = now - timedelta(days=max(1, int(idle_days)))
    with _connect() as conn:
        row = conn.execute(
            "SELECT user_id, expires_at, last_seen_at, revoked_at FROM persistent_sessions WHERE token_hash = ?",
            (token_hash,),
        ).fetchone()
        if not row or row["revoked_at"]:
            return None
        try:
            expiry = datetime.fromisoformat(row["expires_at"])
            last_seen = datetime.fromisoformat(row["last_seen_at"])
        except (TypeError, ValueError):
            conn.execute("DELETE FROM persistent_sessions WHERE token_hash = ?", (token_hash,))
            return None
        if expiry <= now or last_seen <= idle_cutoff:
            conn.execute("DELETE FROM persistent_sessions WHERE token_hash = ?", (token_hash,))
            return None
        conn.execute(
            "UPDATE persistent_sessions SET last_seen_at = ? WHERE token_hash = ?",
            (_iso(now), token_hash),
        )
        return str(row["user_id"])


def revoke_persistent_session(token: str | None) -> None:
    if not token or not isinstance(token, str) or len(token) > 256:
        return
    init_store()
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with _connect() as conn:
        conn.execute(
            "UPDATE persistent_sessions SET revoked_at = ? WHERE token_hash = ?",
            (_iso(_now()), digest),
        )


def create_conversation(user_id: str, title: str = "New conversation") -> str:
    init_store()
    conversation_id = uuid.uuid4().hex
    now = _iso(_now())
    with _connect() as conn:
        conn.execute(
            "INSERT INTO conversations(id,user_id,title,created_at,updated_at) VALUES(?,?,?,?,?)",
            (conversation_id, str(user_id), title.strip()[:100] or "New conversation", now, now),
        )
    return conversation_id


def list_conversations(user_id: str, limit: int = 20) -> list[dict[str, Any]]:
    init_store()
    with _connect() as conn:
        rows = conn.execute(
            "SELECT id,title,created_at,updated_at FROM conversations WHERE user_id = ? ORDER BY updated_at DESC LIMIT ?",
            (str(user_id), max(1, min(int(limit), 100))),
        ).fetchall()
    return [dict(row) for row in rows]


def load_chat_messages(user_id: str, conversation_id: str) -> list[dict[str, str]]:
    init_store()
    with _connect() as conn:
        owned = conn.execute(
            "SELECT 1 FROM conversations WHERE id = ? AND user_id = ?",
            (str(conversation_id), str(user_id)),
        ).fetchone()
        if not owned:
            return []
        rows = conn.execute(
            "SELECT role,content,created_at FROM chat_messages WHERE conversation_id = ? AND user_id = ? ORDER BY id ASC",
            (str(conversation_id), str(user_id)),
        ).fetchall()
    return [dict(row) for row in rows]


def save_chat_message(user_id: str, conversation_id: str, role: str, content: str) -> None:
    if role not in {"user", "assistant"}:
        raise ValueError("Unsupported chat role")
    text = str(content).strip()
    if not text:
        return
    init_store()
    now = _iso(_now())
    with _connect() as conn:
        owned = conn.execute(
            "SELECT title FROM conversations WHERE id = ? AND user_id = ?",
            (str(conversation_id), str(user_id)),
        ).fetchone()
        if not owned:
            raise ValueError("Conversation not found for this account")
        conn.execute(
            "INSERT INTO chat_messages(conversation_id,user_id,role,content,created_at) VALUES(?,?,?,?,?)",
            (str(conversation_id), str(user_id), role, text, now),
        )
        title = owned["title"]
        if role == "user" and title == "New conversation":
            compact = " ".join(text.split())
            new_title = compact[:67] + ("…" if len(compact) > 67 else "")
            conn.execute(
                "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ? AND user_id = ?",
                (new_title or "New conversation", now, str(conversation_id), str(user_id)),
            )
        else:
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ? AND user_id = ?",
                (now, str(conversation_id), str(user_id)),
            )
