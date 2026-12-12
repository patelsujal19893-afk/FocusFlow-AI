"""Create (or reset) a FocusFlow AI demo account full of realistic study data.

Run from the AI-Study-Planner-main folder:
    python create_demo_account.py

Log in with:
    Email:    demo@focusflow.app
    Password: FocusFlow2026!

Every run rebuilds the demo account's study data from scratch, with dates
relative to today, so the calendar, charts, streak and deadlines always look
current. Only the demo account is touched; other accounts are left alone.
This is demonstration data, not real study records.
"""
from __future__ import annotations

import random
import shutil
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

import app_store
import auth
import db

DEMO_NAME = "Sujal Patel"
DEMO_EMAIL = "demo@focusflow.app"
DEMO_PASSWORD = "FocusFlow2026!"
BASE_DIR = Path(__file__).resolve().parent

TODAY = date.today()

# (subject, title, days from today, difficulty 1-10, importance 1-10, hours)
PENDING_TASKS = [
    ("Advanced Software Engineering", "Write COCOMO and cost estimation section", 2, 8, 9, 3.0),
    ("Advanced Software Engineering", "Finalise UML and architecture diagrams", 4, 6, 8, 2.5),
    ("Machine Learning", "Revise random forests and decision trees", 5, 7, 7, 2.0),
    ("Data Science", "Finish pandas data-cleaning lab", 1, 4, 6, 1.5),
    ("Machine Learning", "Past exam paper practice (2025)", 9, 8, 9, 4.0),
    ("Cyber Security", "Read OWASP Top 10 lecture notes", 7, 5, 6, 2.0),
    ("Cyber Security", "Password hashing lab write-up", 12, 6, 7, 2.5),
    ("Research Methods", "Draft literature review outline", 15, 7, 8, 3.5),
    ("Data Science", "Visualisation mini-project", 18, 6, 7, 3.0),
    ("Advanced Software Engineering", "Prepare group presentation slides", 20, 5, 8, 2.0),
]
# (subject, title, deadline days ago, completed days ago, difficulty, importance, hours)
COMPLETED_TASKS = [
    ("Advanced Software Engineering", "Week 3 product backlog", 20, 21, 5, 8, 2.0),
    ("Advanced Software Engineering", "Week 4 use case diagram", 14, 15, 6, 7, 2.5),
    ("Machine Learning", "Linear regression worksheet", 18, 17, 5, 6, 1.5),
    ("Data Science", "SQL joins practice", 12, 13, 4, 5, 1.0),
    ("Cyber Security", "Network scanning lab", 9, 8, 7, 7, 3.0),
    ("Research Methods", "Choose research topic", 16, 18, 3, 6, 1.0),
    ("Machine Learning", "Gradient descent notes", 6, 7, 6, 7, 2.0),
    ("Data Science", "Exploratory data analysis quiz", 4, 3, 5, 6, 1.5),
    ("Advanced Software Engineering", "Week 5 CK metrics task", 3, 4, 6, 7, 2.0),
]
SUBJECT_WEIGHTS = {
    "Advanced Software Engineering": 0.34,
    "Machine Learning": 0.26,
    "Data Science": 0.18,
    "Cyber Security": 0.14,
    "Research Methods": 0.08,
}

DEMO_CHAT = [
    ("user", "Can you explain the difference between Agile and COCOMO in simple words?"),
    ("assistant",
     "Sure! **Agile** is *how* a team works: short sprints, a prioritised backlog and regular reviews, "
     "so the plan can change as you learn.\n\n**COCOMO** is a *cost-estimation model*: it predicts effort "
     "(person-months) and schedule from the size of the code in KLOC.\n\nSo Agile organises the work, while COCOMO "
     "helps you estimate how big the work is. Many teams use both: an early COCOMO estimate for budgeting, "
     "then sprints to deliver."),
    ("user", "Give me a quick example of the Basic COCOMO formula."),
    ("assistant",
     "For an *organic* project: **Effort = 2.4 × (KLOC)^1.05**.\n\nWith 2 KLOC: 2.4 × 2^1.05 ≈ **4.97 person-months**.\n"
     "Development time = 2.5 × 4.97^0.38 ≈ **4.6 months**, so about **1.1 people** on average."),
]


def find_or_create_account() -> str:
    user = auth.authenticate(DEMO_EMAIL, DEMO_PASSWORD)
    if user is None:
        try:
            user = auth.create_account(DEMO_NAME, DEMO_EMAIL, DEMO_PASSWORD)
        except ValueError as error:
            raise SystemExit(
                f"An account with {DEMO_EMAIL} exists but the password is different. "
                "Delete that account or change DEMO_EMAIL in this script."
            ) from error
    return user["id"]


def reset_study_database(user_id: str) -> Path:
    folder = BASE_DIR / "user_data" / user_id
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    db_path = folder / "study_planner.db"
    db.set_db_path(db_path)
    db.init_db()
    return db_path


def add_tasks(db_path: Path) -> dict[str, list[int]]:
    for subject, title, days, difficulty, importance, hours in PENDING_TASKS:
        db.add_task(subject, title, TODAY + timedelta(days=days), difficulty, importance, hours)
    ids_by_subject: dict[str, list[int]] = {}
    with closing(sqlite3.connect(db_path)) as conn:
        for subject, title, due_ago, done_ago, difficulty, importance, hours in COMPLETED_TASKS:
            created = datetime.combine(TODAY - timedelta(days=due_ago + 7), datetime.min.time()).replace(hour=10)
            completed = datetime.combine(TODAY - timedelta(days=done_ago), datetime.min.time()).replace(hour=17)
            conn.execute(
                "INSERT INTO tasks(subject, title, deadline, difficulty, importance, estimated_hours, status, created_at, completed_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 'completed', ?, ?)",
                (subject, title, (TODAY - timedelta(days=due_ago)).isoformat(), difficulty, importance, hours,
                 created.isoformat(), completed.isoformat()),
            )
            conn.execute(
                "INSERT INTO progress_events(event_type, task_id, subject, value, notes, created_at) VALUES ('task_completed', last_insert_rowid(), ?, ?, ?, ?)",
                (subject, hours, title, completed.isoformat()),
            )
        conn.commit()
        for row in conn.execute("SELECT id, subject FROM tasks"):
            ids_by_subject.setdefault(row[1], []).append(row[0])
    return ids_by_subject


def add_study_sessions(ids_by_subject: dict[str, list[int]]) -> int:
    rng = random.Random(2026)
    subjects = list(SUBJECT_WEIGHTS)
    weights = list(SUBJECT_WEIGHTS.values())
    sessions = 0
    for days_ago in range(27, -1, -1):
        day = TODAY - timedelta(days=days_ago)
        # rest days on some weekends and a couple of busy-week gaps; the last 6 days are all study days (streak)
        if days_ago > 5 and (day.weekday() == 6 or days_ago in (11, 19, 24)):
            continue
        for _ in range(rng.choice([1, 1, 2, 2, 3])):
            subject = rng.choices(subjects, weights)[0]
            hours = round(rng.uniform(0.5, 2.0) * 4) / 4  # quarter hours
            task_id = rng.choice(ids_by_subject.get(subject, [None]))
            db.log_study_session(task_id, subject, day, hours)
            sessions += 1
    return sessions


def add_settings() -> None:
    db.set_setting("daily_hours", "3.0")
    db.set_setting("weekly_goal", "15.0")
    db.set_setting("daily_start_time", "09:00")
    db.set_setting("theme_mode", "light")
    db.set_setting("motion_mode", "balanced")


def add_demo_chat(user_id: str) -> None:
    app_store.init_store()
    with closing(sqlite3.connect(app_store.STORE_PATH)) as conn:
        old = [r[0] for r in conn.execute("SELECT id FROM conversations WHERE user_id = ?", (user_id,))]
        for cid in old:
            conn.execute("DELETE FROM chat_messages WHERE conversation_id = ?", (cid,))
        conn.execute("DELETE FROM conversations WHERE user_id = ?", (user_id,))
        conn.commit()
    conversation = app_store.create_conversation(user_id, "Agile vs COCOMO (demo)")
    for role, text in DEMO_CHAT:
        app_store.save_chat_message(user_id, conversation, role, text)


def main() -> None:
    user_id = find_or_create_account()
    db_path = reset_study_database(user_id)
    ids = add_tasks(db_path)
    sessions = add_study_sessions(ids)
    add_settings()
    add_demo_chat(user_id)
    pending = len(db.list_tasks("pending"))
    completed = len(db.list_tasks("completed"))
    hours = sum(float(r["hours"]) for r in db.list_study_logs())
    print("Demo account ready")
    print(f"  Email:    {DEMO_EMAIL}")
    print(f"  Password: {DEMO_PASSWORD}")
    print(f"  {pending} pending tasks, {completed} completed tasks, {sessions} study sessions ({hours:.1f} h), "
          f"streak {db.get_study_streak()} days, 1 saved chat")


if __name__ == "__main__":
    main()
