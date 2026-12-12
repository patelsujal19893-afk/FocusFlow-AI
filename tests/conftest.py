"""Shared pytest fixtures for the FocusFlow AI test suite.

Every test that touches SQLite gets its own temporary database file, so the
real user data is never read or changed during testing.
"""
import ast
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """Point db.py at an empty temporary database and create the schema."""
    import db

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "study_planner_test.db")
    db.init_db()
    return db


@pytest.fixture
def temp_auth(tmp_path, monkeypatch):
    import auth

    monkeypatch.setattr(auth, "AUTH_DB", tmp_path / "user_accounts_test.sqlite3")
    return auth


@pytest.fixture
def temp_store(tmp_path, monkeypatch):
    import app_store

    monkeypatch.setattr(app_store, "STORE_PATH", tmp_path / "appdata_test.sqlite3")
    app_store.init_store()
    return app_store


def make_task(task_id=1, subject="Maths", title="Revise algebra", days_ahead=3,
              difficulty=3, importance=4, hours=4.0, status="pending", logged=0.0):
    return {
        "id": task_id,
        "subject": subject,
        "title": title,
        "deadline": (date.today() + timedelta(days=days_ahead)).isoformat(),
        "difficulty": difficulty,
        "importance": importance,
        "estimated_hours": hours,
        "status": status,
        "logged_hours": logged,
        "completed_at": None,
    }


@pytest.fixture
def task_factory():
    return make_task


@pytest.fixture(scope="session")
def ui_helpers():
    """Load the pure validation helpers from app_problem.py without running Streamlit.

    app_problem.py executes Streamlit page code on import, so the three pure
    functions are extracted with the ast module and executed on their own.
    (Moving them into a separate module would remove the need for this.)
    """
    source = (PROJECT_ROOT / "app_problem.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    wanted = {"validate_quiz_questions", "score_quiz", "validate_flashcards"}
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in wanted]
    module = ast.Module(body=[ast.parse("from __future__ import annotations").body[0], *nodes], type_ignores=[])
    namespace: dict = {}
    exec(compile(module, "app_problem_helpers", "exec"), namespace)
    return namespace
