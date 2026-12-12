"""Unit tests for the inherited planning logic (ai_engine.py, scheduler.py).

These act as regression tests: they confirm the original planner behaviour
still works after the FocusFlow AI enhancements were added around it.
"""
from datetime import date, datetime, timedelta

import ai_engine
import scheduler


def test_heuristic_priority_rewards_nearer_deadline(task_factory):
    near = task_factory(days_ahead=1)
    far = task_factory(days_ahead=20)
    assert ai_engine.heuristic_priority(near) > ai_engine.heuristic_priority(far)


def test_heuristic_priority_formula(task_factory):
    task = task_factory(days_ahead=4, difficulty=3, importance=4, hours=4.0)
    # (14 - 4) + 3 + 4 + 4 * 0.5 = 19
    assert ai_engine.heuristic_priority(task) == 19.0


def test_score_tasks_without_history_uses_neutral_probability(task_factory):
    tasks = [task_factory(1, days_ahead=10), task_factory(2, days_ahead=1)]
    scored = ai_engine.score_tasks(tasks, [], tasks)
    assert [t["id"] for t in scored] == [2, 1]  # most urgent first
    assert all(t["completion_probability"] == 0.5 for t in scored)
    assert all(t["remaining_hours"] == 4.0 for t in scored)


def test_score_tasks_trains_models_with_enough_history(task_factory):
    completed = []
    for i in range(12):
        t = task_factory(100 + i, days_ahead=-i, status="completed", logged=4.0 if i % 2 else 0.5)
        t["completed_at"] = datetime.combine(date.today() - timedelta(days=i), datetime.min.time()).isoformat()
        completed.append(t)
    pending = [task_factory(1, days_ahead=2)]
    scored = ai_engine.score_tasks(pending, completed, completed + pending)
    assert len(scored) == 1
    assert 0.0 <= scored[0]["completion_probability"] <= 1.0


def test_recommend_next_task_prefers_weak_subject(task_factory):
    scored = [
        dict(task_factory(1, subject="Maths"), priority_score=20.0, remaining_hours=2.0),
        dict(task_factory(2, subject="Physics"), priority_score=18.0, remaining_hours=2.0),
    ]
    hours = [{"subject": "Maths", "total_hours": 10}, {"subject": "Physics", "total_hours": 10}]
    best, message, reasons = ai_engine.recommend_next_task(scored, "Physics", hours)
    assert best["id"] == 2
    assert "low completion rate in this subject" in reasons
    assert "Physics" in message


def test_recommend_next_task_with_no_pending_tasks():
    best, message, reasons = ai_engine.recommend_next_task([], None, [])
    assert best is None and reasons == []


def test_rank_delay_risk_orders_by_risk(task_factory):
    tasks = [
        dict(task_factory(1, days_ahead=13), completion_probability=0.9),
        dict(task_factory(2, days_ahead=1), completion_probability=0.2),
    ]
    ranked = ai_engine.rank_delay_risk_tasks(tasks)
    assert ranked[0]["id"] == 2
    assert ranked[0]["delay_risk_score"] > ranked[1]["delay_risk_score"]


def test_timetable_respects_daily_hours(task_factory):
    tasks = [dict(task_factory(1, hours=5.0), remaining_hours=5.0)]
    plan = scheduler.generate_timetable(tasks, daily_hours=2.0)
    assert sum(row["hours"] for row in plan) == 5.0
    per_day = {}
    for row in plan:
        per_day[row["date"]] = per_day.get(row["date"], 0) + row["hours"]
    assert max(per_day.values()) <= 2.0


def test_timetable_zero_hours_returns_empty(task_factory):
    assert scheduler.generate_timetable([dict(task_factory(), remaining_hours=3)], 0) == []


def test_weekly_plan_blocks_are_at_most_90_minutes(task_factory):
    tasks = [dict(task_factory(1, hours=6.0), remaining_hours=6.0, priority_score=10.0)]
    plan = scheduler.generate_weekly_action_plan(tasks, daily_hours=3.0, weak_subject=None)
    assert plan and all(row["hours"] <= 1.5 for row in plan)
    assert round(sum(row["hours"] for row in plan), 2) == 6.0


def test_weekly_plan_marks_weak_subject_balance(task_factory):
    tasks = [
        dict(task_factory(1, subject="Maths", hours=3.0), remaining_hours=3.0, priority_score=50.0),
        dict(task_factory(2, subject="Physics", hours=3.0), remaining_hours=3.0, priority_score=1.0),
    ]
    plan = scheduler.generate_weekly_action_plan(tasks, daily_hours=3.0, weak_subject="Physics")
    assert any(row["focus_type"] == "weak-subject-balance" for row in plan)
