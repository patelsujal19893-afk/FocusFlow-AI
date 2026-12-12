"""Integration tests for persistence (db.py) and the new security modules
(auth.py, app_store.py) against real temporary SQLite databases."""
import sqlite3
from contextlib import closing
from datetime import date, timedelta

import pytest


# ---------- db.py (inherited data layer) ----------

def test_add_and_list_task(temp_db):
    temp_db.add_task("  Maths ", " Revise algebra ", date.today() + timedelta(days=3), 3, 4, 2.5)
    tasks = temp_db.list_tasks()
    assert len(tasks) == 1
    assert tasks[0]["subject"] == "Maths" and tasks[0]["title"] == "Revise algebra"
    assert tasks[0]["status"] == "pending"


def test_mark_task_completed(temp_db):
    temp_db.add_task("Maths", "Algebra", date.today(), 2, 2, 1.0)
    task_id = temp_db.list_tasks()[0]["id"]
    temp_db.mark_task_completed(task_id)
    done = temp_db.list_tasks("completed")
    assert len(done) == 1 and done[0]["completed_at"]


def test_log_study_session_and_streak(temp_db):
    temp_db.log_study_session(None, "Maths", date.today(), 1.5)
    assert temp_db.get_study_streak() >= 1
    assert len(temp_db.list_study_logs()) == 1


def test_settings_round_trip(temp_db):
    assert temp_db.get_setting("daily_hours", "3") == "3"
    temp_db.set_setting("daily_hours", "5")
    assert temp_db.get_setting("daily_hours", "3") == "5"


def test_due_reminders_window(temp_db):
    temp_db.add_task("Maths", "Soon", date.today() + timedelta(days=1), 2, 2, 1.0)
    temp_db.add_task("Maths", "Later", date.today() + timedelta(days=30), 2, 2, 1.0)
    titles = [r["title"] for r in temp_db.get_due_reminders(days_ahead=2)]
    assert "Soon" in titles and "Later" not in titles


# ---------- auth.py (new: student accounts) ----------

def test_create_account_and_login(temp_auth):
    user = temp_auth.create_account("Asha", "Asha@Example.com", "CorrectHorse9!")
    assert user["email"] == "asha@example.com"
    assert temp_auth.authenticate("asha@example.com", "CorrectHorse9!")["id"] == user["id"]


def test_wrong_password_rejected(temp_auth):
    temp_auth.create_account("Asha", "asha@example.com", "CorrectHorse9!")
    assert temp_auth.authenticate("asha@example.com", "wrong") is None
    assert temp_auth.authenticate("nobody@example.com", "CorrectHorse9!") is None


def test_duplicate_email_rejected(temp_auth):
    temp_auth.create_account("Asha", "asha@example.com", "pw1")
    with pytest.raises(ValueError):
        temp_auth.create_account("Other", "ASHA@example.com", "pw2")


def test_password_is_hashed_with_unique_salt(temp_auth):
    temp_auth.create_account("A", "a@example.com", "same-password")
    temp_auth.create_account("B", "b@example.com", "same-password")
    with closing(sqlite3.connect(temp_auth.AUTH_DB)) as conn:
        rows = conn.execute("SELECT password_hash, salt FROM users").fetchall()
    assert all("same-password" not in r[0] for r in rows)
    assert rows[0][0] != rows[1][0] and rows[0][1] != rows[1][1]


# ---------- app_store.py (new: remember-me sessions, chat history) ----------

def test_persistent_session_valid_then_revoked(temp_store):
    token = temp_store.create_persistent_session("user-1")
    assert temp_store.get_persistent_session(token) == "user-1"
    temp_store.revoke_persistent_session(token)
    assert temp_store.get_persistent_session(token) is None


def test_session_token_not_stored_in_plain_text(temp_store):
    token = temp_store.create_persistent_session("user-1")
    with closing(sqlite3.connect(temp_store.STORE_PATH)) as conn:
        stored = [r[0] for r in conn.execute("SELECT token_hash FROM persistent_sessions")]
    assert token not in stored and len(stored[0]) == 64


def test_invalid_tokens_rejected(temp_store):
    assert temp_store.get_persistent_session(None) is None
    assert temp_store.get_persistent_session("x" * 300) is None
    assert temp_store.get_persistent_session("unknown-token") is None


def test_chat_history_is_isolated_per_user(temp_store):
    conv = temp_store.create_conversation("user-1")
    temp_store.save_chat_message("user-1", conv, "user", "What is COCOMO?")
    temp_store.save_chat_message("user-1", conv, "assistant", "An estimation model.")
    assert [m["role"] for m in temp_store.load_chat_messages("user-1", conv)] == ["user", "assistant"]
    assert temp_store.load_chat_messages("user-2", conv) == []


# ---------- regression tests for the defects fixed on 8 Dec 2026 ----------

def test_connections_are_closed(temp_db, recwarn):
    import gc
    gc.collect()
    recwarn.clear()
    temp_db.add_task("Maths", "Algebra", date.today(), 2, 2, 1.0)
    temp_db.list_tasks()
    gc.collect()
    assert not [w for w in recwarn if issubclass(w.category, ResourceWarning)]


def test_each_session_uses_its_own_database(tmp_path, monkeypatch):
    """Defect D2: two sessions (threads) must not share one global database path."""
    import threading
    import db

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "default.db")
    results = {}

    def session(name):
        db.set_db_path(tmp_path / f"{name}.db")
        db.init_db()
        db.add_task("Subject", f"task of {name}", date.today(), 1, 1, 1.0)
        results[name] = [t["title"] for t in db.list_tasks()]

    threads = [threading.Thread(target=session, args=(n,)) for n in ("alice", "bob")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results == {"alice": ["task of alice"], "bob": ["task of bob"]}


def test_legacy_password_hash_is_upgraded(temp_auth):
    """Defect D5: old 310,000-iteration hashes still work and are upgraded to 600,000."""
    import os
    salt = os.urandom(16)
    old_hash = temp_auth._hash_password("pw-old", salt, temp_auth.LEGACY_PBKDF2_ITERATIONS)
    temp_auth._init_auth_db()
    with temp_auth._connect() as conn:
        conn.execute("INSERT INTO users(id, name, email, password_hash, salt) VALUES ('u1','Old','old@example.com',?,?)",
                     (old_hash, salt.hex()))
    assert temp_auth.authenticate("old@example.com", "pw-old")["id"] == "u1"
    with closing(sqlite3.connect(temp_auth.AUTH_DB)) as conn:
        new_hash = conn.execute("SELECT password_hash FROM users WHERE id='u1'").fetchone()[0]
    assert new_hash == temp_auth._hash_password("pw-old", salt)
    assert temp_auth.authenticate("old@example.com", "pw-old")["id"] == "u1"


# ---------- edit and delete tasks (Trello story 1) ----------

def test_update_task_changes_details(temp_db):
    temp_db.add_task("Maths", "Algebra", date.today(), 2, 2, 1.0)
    task_id = temp_db.list_tasks()[0]["id"]
    assert temp_db.update_task(task_id, " Physics ", "Kinematics", date.today() + timedelta(days=5), 7, 8, 3.5)
    task = temp_db.list_tasks()[0]
    assert (task["subject"], task["title"], task["difficulty"], task["estimated_hours"]) == ("Physics", "Kinematics", 7, 3.5)


def test_update_task_rejects_blank_title(temp_db):
    temp_db.add_task("Maths", "Algebra", date.today(), 2, 2, 1.0)
    task_id = temp_db.list_tasks()[0]["id"]
    with pytest.raises(ValueError):
        temp_db.update_task(task_id, "Maths", "  ", date.today(), 2, 2, 1.0)


def test_delete_task_keeps_logged_hours(temp_db):
    temp_db.add_task("Maths", "Algebra", date.today(), 2, 2, 1.0)
    task_id = temp_db.list_tasks()[0]["id"]
    temp_db.log_study_session(task_id, "Maths", date.today(), 1.5)
    assert temp_db.delete_task(task_id)
    assert temp_db.list_tasks() == []
    logs = temp_db.list_study_logs()
    assert len(logs) == 1 and logs[0]["hours"] == 1.5
    assert temp_db.delete_task(task_id) is False
