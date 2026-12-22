from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.scheduler.engine import generate_schedule_proposal


def _base_profile(**overrides):
    prof = {
        "timezone": "Asia/Kolkata",
        "wake_time": "06:30",
        "sleep_time": "23:00",
        "preferred_start": "08:00",
        "preferred_end": "21:00",
        "min_session_minutes": 25,
        "max_session_minutes": 90,
        "break_minutes": 10,
        "learning_enabled": True,
        "learning_reset_at": None,
        "schedule_version": 1,
    }
    prof.update(overrides)
    return prof


def _windows_all_week(start="08:00", end="20:00"):
    return [
        {"weekday": wd, "start_time": start, "end_time": end, "is_available": True}
        for wd in range(7)
    ]


def test_sch_01_higher_weighted_score_placed_first():
    tz = ZoneInfo("Asia/Kolkata")
    now = datetime(2026, 12, 16, 10, 0, tzinfo=tz).astimezone(timezone.utc)
    tasks = [
        {
            "id": "t-low",
            "name": "Low Priority Reading",
            "category": "Personal Growth",
            "priority": 1,
            "daily_hours": 1.0,
            "estimated_minutes": 60,
            "remaining_minutes": 60,
            "start_date": "2026-12-16",
            "deadline": "2026-12-20",
            "status": "pending",
        },
        {
            "id": "t-high",
            "name": "Urgent Assignment",
            "category": "Academics",
            "priority": 5,
            "daily_hours": 1.0,
            "estimated_minutes": 60,
            "remaining_minutes": 60,
            "start_date": "2026-12-16",
            "deadline": "2026-12-16",
            "status": "pending",
        },
    ]
    # Only one 60-min slot today, and no more slots on subsequent days for t-high (deadline today)
    windows = [{"weekday": date(2026, 12, 16).weekday(), "start_time": "10:00", "end_time": "11:00", "is_available": True}]
    prop = generate_schedule_proposal(
        tasks=tasks,
        availability_windows=windows,
        fixed_commitments=[],
        current_schedule=[],
        history=[],
        profile=_base_profile(),
        now_utc=now,
        horizon_days=3,
    )
    assert len(prop["proposed_sessions"]) == 1
    assert prop["proposed_sessions"][0]["task_id"] == "t-high"
    assert prop["unallocated_minutes"] == 60
    assert prop["unallocated_work"][0]["task_id"] == "t-low"


def test_sch_02_and_worked_example_fixed_commitment_no_overlap():
    tz = ZoneInfo("Asia/Kolkata")
    now = datetime(2026, 12, 16, 16, 0, tzinfo=tz).astimezone(timezone.utc)
    windows = [{"weekday": date(2026, 12, 16).weekday(), "start_time": "16:00", "end_time": "18:00", "is_available": True}]
    fixed_start = datetime(2026, 12, 16, 17, 0, tzinfo=tz).astimezone(timezone.utc).isoformat()
    fixed_end = datetime(2026, 12, 16, 17, 30, tzinfo=tz).astimezone(timezone.utc).isoformat()
    commitments = [{"id": "c1", "title": "Team Sync", "start_at": fixed_start, "end_at": fixed_end, "is_active": True}]
    tasks = [
        {
            "id": "task-a",
            "name": "Task A Assignment",
            "category": "Academics",
            "priority": 5,
            "daily_hours": 1.0,
            "estimated_minutes": 60,
            "remaining_minutes": 60,
            "start_date": "2026-12-16",
            "deadline": "2026-12-16",
            "status": "pending",
        },
        {
            "id": "task-b",
            "name": "Task B Revision",
            "category": "Academics",
            "priority": 3,
            "daily_hours": 0.5,
            "estimated_minutes": 30,
            "remaining_minutes": 30,
            "start_date": "2026-12-16",
            "deadline": "2026-12-19",
            "status": "pending",
        },
    ]
    prop = generate_schedule_proposal(
        tasks=tasks,
        availability_windows=windows,
        fixed_commitments=commitments,
        current_schedule=[],
        history=[],
        profile=_base_profile(),
        now_utc=now,
        horizon_days=4,
    )
    sessions = prop["proposed_sessions"]
    assert len(sessions) == 2
    s_a = next(s for s in sessions if s["task_id"] == "task-a")
    s_b = next(s for s in sessions if s["task_id"] == "task-b")
    assert datetime.fromisoformat(s_a["start_at"]).astimezone(tz).strftime("%H:%M") == "16:00"
    assert datetime.fromisoformat(s_a["end_at"]).astimezone(tz).strftime("%H:%M") == "17:00"
    assert datetime.fromisoformat(s_b["start_at"]).astimezone(tz).strftime("%H:%M") == "17:30"
    assert datetime.fromisoformat(s_b["end_at"]).astimezone(tz).strftime("%H:%M") == "18:00"


def test_sch_04_unallocated_effort_reported_when_insufficient_capacity():
    tz = ZoneInfo("Asia/Kolkata")
    now = datetime(2026, 12, 16, 20, 0, tzinfo=tz).astimezone(timezone.utc)
    windows = [{"weekday": date(2026, 12, 16).weekday(), "start_time": "20:00", "end_time": "21:00", "is_available": True}]
    tasks = [
        {
            "id": "t1",
            "name": "Large Report",
            "category": "Projects",
            "priority": 5,
            "daily_hours": 3.0,
            "estimated_minutes": 180,
            "remaining_minutes": 180,
            "start_date": "2026-12-16",
            "deadline": "2026-12-16",
            "status": "pending",
        }
    ]
    prop = generate_schedule_proposal(
        tasks=tasks,
        availability_windows=windows,
        fixed_commitments=[],
        current_schedule=[],
        history=[],
        profile=_base_profile(),
        now_utc=now,
        horizon_days=2,
    )
    # 180 min split into 90 + 90; neither 90-min chunk fits in 60-min window -> 180 min unallocated, no fabricated slots
    assert prop["unallocated_minutes"] == 180
    assert len(prop["proposed_sessions"]) == 0
    assert prop["unallocated_work"][0]["suggested_next_date"] == "2026-12-17"


def test_sch_05_and_06_preserves_completed_and_recalculates_remaining():
    tz = ZoneInfo("Asia/Kolkata")
    now = datetime(2026, 12, 16, 10, 0, tzinfo=tz).astimezone(timezone.utc)
    completed_sess = {
        "id": "sess-done",
        "task_id": "t-done",
        "start_at": datetime(2026, 12, 16, 9, 0, tzinfo=tz).astimezone(timezone.utc).isoformat(),
        "end_at": datetime(2026, 12, 16, 10, 0, tzinfo=tz).astimezone(timezone.utc).isoformat(),
        "planned_minutes": 60,
        "status": "completed",
        "source": "scheduler",
    }
    tasks = [
        {
            "id": "t-done",
            "name": "Completed Early",
            "category": "Academics",
            "priority": 4,
            "daily_hours": 1.0,
            "estimated_minutes": 60,
            "remaining_minutes": 0,
            "start_date": "2026-12-16",
            "deadline": "2026-12-16",
            "status": "completed",
        },
        {
            "id": "t-skip",
            "name": "Skipped Item",
            "category": "Other",
            "priority": 2,
            "daily_hours": 1.0,
            "estimated_minutes": 60,
            "remaining_minutes": 60,
            "start_date": "2026-12-16",
            "deadline": "2026-12-17",
            "status": "skipped",
        },
        {
            "id": "t-next",
            "name": "Next Active Task",
            "category": "Technical Skills",
            "priority": 4,
            "daily_hours": 1.0,
            "estimated_minutes": 60,
            "remaining_minutes": 60,
            "start_date": "2026-12-16",
            "deadline": "2026-12-17",
            "status": "pending",
        },
    ]
    prop = generate_schedule_proposal(
        tasks=tasks,
        availability_windows=_windows_all_week("09:00", "12:00"),
        fixed_commitments=[],
        current_schedule=[completed_sess],
        history=[completed_sess],
        profile=_base_profile(),
        now_utc=now,
        horizon_days=2,
    )
    assert "sess-done" in prop["preserved_session_ids"]
    scheduled_task_ids = {s["task_id"] for s in prop["proposed_sessions"]}
    assert scheduled_task_ids == {"t-next"}


def test_sch_09_two_sessions_never_overlap_and_include_breaks():
    tz = ZoneInfo("Asia/Kolkata")
    now = datetime(2026, 12, 16, 8, 0, tzinfo=tz).astimezone(timezone.utc)
    tasks = [
        {
            "id": f"t-{i}",
            "name": f"Task {i}",
            "category": "Academics",
            "priority": 3 + (i % 2),
            "daily_hours": 1.0,
            "estimated_minutes": 60,
            "remaining_minutes": 60,
            "start_date": "2026-12-16",
            "deadline": "2026-12-18",
            "status": "pending",
        }
        for i in range(4)
    ]
    prop = generate_schedule_proposal(
        tasks=tasks,
        availability_windows=_windows_all_week("08:00", "13:00"),
        fixed_commitments=[],
        current_schedule=[],
        history=[],
        profile=_base_profile(break_minutes=10),
        now_utc=now,
        horizon_days=3,
    )
    sessions = sorted(prop["proposed_sessions"], key=lambda s: s["start_at"])
    assert len(sessions) == 4
    for a, b in zip(sessions, sessions[1:]):
        a_end = datetime.fromisoformat(a["end_at"])
        b_start = datetime.fromisoformat(b["start_at"])
        assert b_start >= a_end + timedelta(minutes=10)


def test_sch_10_neutral_learning_score_when_no_history():
    tz = ZoneInfo("Asia/Kolkata")
    now = datetime(2026, 12, 16, 9, 0, tzinfo=tz).astimezone(timezone.utc)
    tasks = [
        {
            "id": "t1",
            "name": "Study DSA",
            "category": "Academics",
            "priority": 3,
            "daily_hours": 1.0,
            "estimated_minutes": 60,
            "remaining_minutes": 60,
            "start_date": "2026-12-16",
            "deadline": "2026-12-17",
            "status": "pending",
        }
    ]
    prop = generate_schedule_proposal(
        tasks=tasks,
        availability_windows=_windows_all_week("09:00", "12:00"),
        fixed_commitments=[],
        current_schedule=[],
        history=[],
        profile=_base_profile(),
        now_utc=now,
        horizon_days=2,
    )
    assert prop["proposed_sessions"][0]["score_components"]["learning"] == 0.5
