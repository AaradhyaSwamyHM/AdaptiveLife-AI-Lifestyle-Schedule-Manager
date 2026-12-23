r"""
Seed a complete, presentation-ready 1-week (+ 3 prior weeks for trend) demo account:
  Email:    aaradhyaswamyhm10@gmail.com
  Password: 123456

Safe & idempotent: ONLY touches this demo user's records in local SQLite (app.db).
Run from backend/:
    $env:PYTHONPATH="."; .\.venv\Scripts\python.exe scripts/seed_demo_account.py
"""
from __future__ import annotations

import sys
import uuid
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.core.db import DEFAULT_NOTIFICATION_SETTINGS, get_store
from app.services.report_service import get_category_report, get_daily_report, get_weekly_report

DEMO_EMAIL = "aaradhyaswamyhm10@gmail.com"
DEMO_PASSWORD = "123456"
DEMO_NAME = "Aaradhya Swamy H M"
TZ = ZoneInfo("Asia/Kolkata")


def _utc_iso(d: date, hh: int, mm: int) -> str:
    return datetime.combine(d, time(hh, mm), tzinfo=TZ).astimezone(timezone.utc).isoformat()


def _insert_session(
    store,
    user_id: str,
    task_id: str,
    d: date,
    start_hh: int,
    start_mm: int,
    planned_minutes: int,
    status: str,
    actual_minutes: int | None = None,
    schedule_version: int = 3,
    source: str = "scheduler",
) -> str:
    sess_id = str(uuid.uuid4())
    st_dt = datetime.combine(d, time(start_hh, start_mm), tzinfo=TZ).astimezone(timezone.utc)
    en_dt = st_dt + timedelta(minutes=planned_minutes)
    created_at = (st_dt - timedelta(hours=10)).isoformat()
    with store._lock, store._conn:
        store._conn.execute(
            """
            INSERT INTO schedule_sessions (
                id, user_id, task_id, start_at, end_at, planned_minutes,
                actual_minutes, status, source, schedule_version, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sess_id,
                user_id,
                task_id,
                st_dt.isoformat(),
                en_dt.isoformat(),
                planned_minutes,
                actual_minutes,
                status,
                source,
                schedule_version,
                created_at,
            ),
        )
    return sess_id


def _clear_user_demo_data(store, user_id: str) -> None:
    with store._lock, store._conn:
        for table in (
            "notifications",
            "user_feedback",
            "task_events",
            "schedule_sessions",
            "schedule_proposals",
            "tasks",
            "availability_windows",
            "fixed_commitments",
        ):
            store._conn.execute(f"DELETE FROM {table} WHERE user_id = ?", (user_id,))


def seed_demo_account() -> None:
    store = get_store(get_settings())

    existing = store.get_local_user_by_email(DEMO_EMAIL)
    if existing:
        user_id = existing["id"]
        store.reset_local_password(DEMO_EMAIL, DEMO_PASSWORD)
        _clear_user_demo_data(store, user_id)
        print(f"Reset existing demo user: {DEMO_EMAIL} ({user_id})")
    else:
        user = store.create_local_user(DEMO_EMAIL, DEMO_PASSWORD, full_name=DEMO_NAME)
        user_id = user["id"]
        print(f"Created new demo user: {DEMO_EMAIL} ({user_id})")

    today = datetime.now(timezone.utc).astimezone(TZ).date()
    curr_mon = today - timedelta(days=today.weekday())
    prev_mon = curr_mon - timedelta(days=7)
    w2_mon = curr_mon - timedelta(days=14)
    w1_mon = curr_mon - timedelta(days=21)
    next_mon = curr_mon + timedelta(days=7)

    # 1. Rich realistic profile
    notif_settings = {
        **DEFAULT_NOTIFICATION_SETTINGS,
        "enabled": True,
        "lead_minutes": 15,
        "snooze_minutes": 10,
        "sound": True,
        "vibration": True,
        "require_interaction": True,
        "quiet_start": "23:00",
        "quiet_end": "06:30",
        "urgent_during_quiet": True,
    }
    store.update_profile(
        user_id,
        {
            "full_name": DEMO_NAME,
            "role": "student",
            "interests": ["AI & ML", "Web Development", "System Design", "Data Analytics"],
            "hobbies": ["Morning Run", "Chess", "Reading", "Music"],
            "goals": ["Ace Mini Project Viva", "Master DSA", "Complete Lab Exams", "Stay Fit"],
            "timezone": "Asia/Kolkata",
            "language": "en",
            "voice_enabled": True,
            "theme": "light",
            "wake_time": "06:30",
            "sleep_time": "23:00",
            "preferred_start": "07:00",
            "preferred_end": "21:30",
            "min_session_minutes": 25,
            "max_session_minutes": 90,
            "break_minutes": 10,
            "learning_enabled": True,
            "notification_settings": notif_settings,
            "schedule_version": 5,
        },
    )

    # 2. Availability windows (Mon-Sun) & Fixed Commitments
    windows = []
    for wd in range(7):
        if wd < 5:  # Mon-Fri
            windows.append({"weekday": wd, "start_time": "07:00", "end_time": "08:45", "is_available": True, "label": "Morning Focus"})
            windows.append({"weekday": wd, "start_time": "16:30", "end_time": "22:00", "is_available": True, "label": "Evening Study"})
        else:  # Sat-Sun
            windows.append({"weekday": wd, "start_time": "08:00", "end_time": "21:00", "is_available": True, "label": "Weekend Deep Work"})

    commitments = [
        {
            "title": "College Lectures & Labs",
            "start_at": _utc_iso(today, 9, 0),
            "end_at": _utc_iso(today, 16, 0),
            "recurrence_rule": "DAILY",
            "is_active": True,
        },
        {
            "title": "Lunch Break",
            "start_at": _utc_iso(today, 13, 0),
            "end_at": _utc_iso(today, 14, 0),
            "recurrence_rule": "DAILY",
            "is_active": True,
        },
        {
            "title": "Evening Walk & Refresh",
            "start_at": _utc_iso(today, 17, 30),
            "end_at": _utc_iso(today, 18, 0),
            "recurrence_rule": "DAILY",
            "is_active": True,
        },
    ]
    store.replace_availability(user_id, windows, commitments)

    def add_task(
        name: str,
        desc: str,
        category: str,
        daily_hours: float,
        start_d: date,
        end_d: date,
        priority: int,
        status: str,
        progress: int,
    ) -> dict:
        days = max(1, (end_d - start_d).days + 1)
        est = max(15, int(round(daily_hours * 60 * days)))
        rem = 0 if status == "completed" else max(0, int(round(est * (100 - progress) / 100.0)))
        elapsed = est * 60 if status == "completed" else int(round((est - rem) * 60))
        t = store.create_task(
            user_id,
            {
                "name": name,
                "description": desc,
                "category": category,
                "daily_hours": daily_hours,
                "estimated_minutes": est,
                "remaining_minutes": rem,
                "start_date": start_d.isoformat(),
                "deadline": end_d.isoformat(),
                "priority": priority,
                "status": status,
                "progress_percent": progress,
            },
        )
        store.update_task(user_id, t["id"], {"timer_elapsed_seconds": elapsed})
        store.create_task_event(
            user_id,
            {
                "task_id": t["id"],
                "event_type": "auto_completed" if status == "completed" else "created",
                "new_value": {"status": status, "progress_percent": progress},
                "note": (
                    "Automatically completed when dedicated task timer ended."
                    if status == "completed"
                    else f"Task scheduled ({start_d.isoformat()} → {end_d.isoformat()})."
                ),
            },
        )
        return t

    # 3. Prior Week 1 (Nov 30 - Dec 6): ~55% progress
    t_w1_1 = add_task("Python FastAPI Basics", "REST routing and Pydantic schemas", "Technical Skills", 1.0, w1_mon, w1_mon + timedelta(days=2), 3, "completed", 100)
    t_w1_2 = add_task("Project Synopsis Draft", "Prepare Batch 28 synopsis outline", "Projects", 1.5, w1_mon + timedelta(days=1), w1_mon + timedelta(days=4), 5, "completed", 100)
    t_w1_3 = add_task("Linear Algebra Revision", "Eigenvalues and matrix decomposition", "Academics", 1.0, w1_mon + timedelta(days=2), w1_mon + timedelta(days=5), 3, "delayed", 20)
    t_w1_4 = add_task("Morning Stretch Routine", "20 min mobility and warm-up", "Health & Fitness", 0.5, w1_mon, w1_mon + timedelta(days=5), 2, "skipped", 0)
    _insert_session(store, user_id, t_w1_1["id"], w1_mon, 7, 15, 60, "completed", 55)
    _insert_session(store, user_id, t_w1_2["id"], w1_mon + timedelta(days=2), 18, 15, 90, "completed", 85)
    _insert_session(store, user_id, t_w1_3["id"], w1_mon + timedelta(days=3), 14, 15, 60, "skipped")
    _insert_session(store, user_id, t_w1_4["id"], w1_mon + timedelta(days=4), 15, 0, 30, "skipped")

    # 4. Prior Week 2 (Dec 7 - Dec 13): ~68% progress
    t_w2_1 = add_task("SQLite Schema Design", "Tables, WAL mode, indexes & migrations", "Projects", 1.5, w2_mon, w2_mon + timedelta(days=2), 5, "completed", 100)
    t_w2_2 = add_task("React Hooks & State", "Context API, custom hooks, forms", "Technical Skills", 1.0, w2_mon + timedelta(days=1), w2_mon + timedelta(days=3), 4, "completed", 100)
    t_w2_3 = add_task("DBMS Unit 3 Notes", "Normalization, BCNF and transactions", "Academics", 1.0, w2_mon + timedelta(days=2), w2_mon + timedelta(days=5), 4, "completed", 100)
    t_w2_4 = add_task("Cardio & Core Workout", "3km jog + 15 min core exercises", "Health & Fitness", 0.75, w2_mon, w2_mon + timedelta(days=6), 3, "delayed", 40)
    t_w2_5 = add_task("Resume First Draft", "Add mini project & AI/ML coursework", "Career Development", 1.0, w2_mon + timedelta(days=4), w2_mon + timedelta(days=6), 2, "skipped", 0)
    _insert_session(store, user_id, t_w2_1["id"], w2_mon, 7, 15, 90, "completed", 88)
    _insert_session(store, user_id, t_w2_2["id"], w2_mon + timedelta(days=1), 18, 15, 60, "completed", 60)
    _insert_session(store, user_id, t_w2_3["id"], w2_mon + timedelta(days=3), 7, 30, 60, "completed", 58)
    _insert_session(store, user_id, t_w2_4["id"], w2_mon + timedelta(days=4), 14, 30, 45, "skipped")
    _insert_session(store, user_id, t_w2_5["id"], w2_mon + timedelta(days=5), 14, 15, 60, "completed", 68)

    # 5. Previous Week / Full 7-Day Demo Week (Dec 14 - Dec 20): ~86% progress
    p_tasks = [
        add_task("Scheduler Engine Tuning", "Weighted heuristic scoring & constraints", "Projects", 1.5, prev_mon, prev_mon + timedelta(days=1), 5, "completed", 100),
        add_task("OS Deadlocks & Paging", "Practice Banker's algorithm numericals", "Academics", 1.0, prev_mon + timedelta(days=1), prev_mon + timedelta(days=2), 4, "completed", 100),
        add_task("TARS Voice Assistant Integration", "Whisper STT + edge-tts neural voiceback", "Technical Skills", 1.5, prev_mon + timedelta(days=2), prev_mon + timedelta(days=4), 5, "completed", 100),
        add_task("Morning 3km Run", "Consistent stamina & breathing pace", "Health & Fitness", 0.5, prev_mon, prev_mon + timedelta(days=6), 3, "completed", 100),
        add_task("Service Worker & PWA Offline", "Workbox caching and installable manifest", "Projects", 1.0, prev_mon + timedelta(days=3), prev_mon + timedelta(days=5), 4, "completed", 100),
        add_task("Weekly Self-Reflection", "Review goals and adjust sleep routine", "Personal Growth", 0.5, prev_mon + timedelta(days=5), prev_mon + timedelta(days=6), 2, "completed", 100),
        add_task("GitHub Documentation Polish", "Architecture diagram and setup guide", "Career Development", 1.0, prev_mon + timedelta(days=4), prev_mon + timedelta(days=6), 3, "delayed", 40),
    ]
    prev_sessions = [
        (0, p_tasks[0]["id"], 7, 15, 90, "completed", 86),
        (0, p_tasks[3]["id"], 18, 15, 30, "completed", 30),
        (1, p_tasks[1]["id"], 7, 15, 60, "completed", 58),
        (1, p_tasks[0]["id"], 18, 30, 90, "completed", 92),
        (2, p_tasks[2]["id"], 7, 15, 90, "completed", 88),
        (2, p_tasks[1]["id"], 14, 15, 60, "completed", 60),
        (2, p_tasks[3]["id"], 18, 15, 30, "skipped", None),
        (3, p_tasks[4]["id"], 7, 15, 60, "completed", 60),
        (3, p_tasks[2]["id"], 19, 0, 90, "completed", 85),
        (4, p_tasks[4]["id"], 7, 30, 60, "completed", 56),
        (4, p_tasks[6]["id"], 14, 15, 60, "skipped", None),
        (5, p_tasks[5]["id"], 9, 0, 30, "skipped", None),
        (5, p_tasks[2]["id"], 10, 30, 90, "completed", 90),
        (6, p_tasks[5]["id"], 8, 30, 30, "completed", 29),
        (6, p_tasks[3]["id"], 18, 15, 30, "completed", 30),
    ]
    for offset, tid, hh, mm, pm, st, am in prev_sessions:
        _insert_session(store, user_id, tid, prev_mon + timedelta(days=offset), hh, mm, pm, st, am, schedule_version=4)

    # 6. Current Week (Dec 21 - Dec 27): rich mixed showcase!
    c_ml = add_task("Phase 2 Project Report", "Complete BAIPRJ506 report, diagrams & PDF", "Projects", 2.0, curr_mon, curr_mon + timedelta(days=1), 5, "completed", 100)
    c_run = add_task("Morning 3km Run & Stretch", "Cardio + mobility before study block", "Health & Fitness", 0.5, curr_mon, curr_mon + timedelta(days=1), 3, "completed", 100)
    c_dsa = add_task("DSA Graph Algorithms", "BFS, DFS, Dijkstra & shortest path sets", "Academics", 1.5, curr_mon, curr_mon + timedelta(days=1), 4, "completed", 100)
    c_push = add_task("Web Push & VAPID Setup", "Closed-app Service Worker push notifications", "Technical Skills", 1.5, curr_mon, curr_mon + timedelta(days=1), 5, "completed", 100)
    c_db = add_task("SQLite Weekly Data Audit", "Verify daily bars, donut & trend charts", "Projects", 1.0, curr_mon + timedelta(days=1), curr_mon + timedelta(days=1), 4, "completed", 100)
    c_deck = add_task("Presentation Slide Deck", "12 slides covering architecture & demo", "Academics", 1.0, curr_mon + timedelta(days=1), curr_mon + timedelta(days=1), 5, "completed", 100)

    c_viva = add_task("Final Viva Q&A Rehearsal", "Practice answers on scheduler, RAG & Web Push", "Career Development", 1.5, curr_mon + timedelta(days=1), curr_mon + timedelta(days=2), 5, "in_progress", 65)
    c_cn = add_task("CN Lab Routing Protocols", "OSPF, RIP, Cisco Packet Tracer practice", "Academics", 1.5, curr_mon + timedelta(days=1), curr_mon + timedelta(days=4), 4, "in_progress", 40)
    c_dep = add_task("Live Demo Dress Rehearsal", "Test Render HTTPS PWA, timer & TARS voice", "Technical Skills", 1.0, curr_mon + timedelta(days=2), curr_mon + timedelta(days=3), 4, "pending", 0)
    c_book = add_task("Read Atomic Habits Ch. 5", "Implementation intentions & habit stacking", "Personal Growth", 0.75, curr_mon + timedelta(days=3), curr_mon + timedelta(days=5), 2, "pending", 0)
    c_res = add_task("Portfolio & LinkedIn Update", "Publish GitHub link and live demo URL", "Career Development", 1.0, curr_mon, curr_mon, 3, "delayed", 30)

    curr_sessions = [
        # Mon Dec 21 (100% completed!)
        (0, c_ml["id"], 7, 15, 90, "completed", 87),
        (0, c_run["id"], 18, 15, 30, "completed", 30),
        (0, c_dsa["id"], 19, 0, 90, "completed", 88),
        # Tue Dec 22 (Today: 3 completed, 1 in_progress, 1 skipped -> rich morning/afternoon/evening stats)
        (1, c_push["id"], 7, 15, 90, "completed", 89),
        (1, c_db["id"], 11, 0, 60, "completed", 55),
        (1, c_deck["id"], 18, 15, 60, "completed", 60),
        (1, c_viva["id"], 20, 0, 60, "in_progress", None),
        (1, c_res["id"], 14, 15, 60, "skipped", None),
        (0, c_db["id"], 14, 0, 45, "completed", 45),
        # Wed Dec 23 (mix of upcoming planned)
        (2, c_viva["id"], 7, 15, 90, "planned", None),
        (2, c_dep["id"], 18, 15, 60, "planned", None),
        # Thu Dec 24
        (3, c_cn["id"], 7, 15, 90, "planned", None),
        (3, c_book["id"], 19, 0, 45, "planned", None),
        # Fri Dec 25
        (4, c_cn["id"], 8, 30, 90, "planned", None),
        # Sat Dec 26
        (5, c_book["id"], 9, 30, 45, "planned", None),
    ]
    for offset, tid, hh, mm, pm, st, am in curr_sessions:
        _insert_session(store, user_id, tid, curr_mon + timedelta(days=offset), hh, mm, pm, st, am, schedule_version=5)

    # 7. Next Week (Dec 28 - Jan 3): future scheduled tasks for '>' button preview
    n_exam = add_task("CN Lab Final Exam Prep", "Socket programming & subnetting mock tests", "Academics", 2.0, next_mon, next_mon + timedelta(days=3), 5, "pending", 0)
    n_gym = add_task("New Week Fitness Plan", "4-day strength & cardio split", "Health & Fitness", 0.75, next_mon, next_mon + timedelta(days=4), 3, "pending", 0)
    n_ai = add_task("RAG Evaluation Benchmark", "Compare TF-IDF retrieval vs embeddings", "Projects", 1.5, next_mon + timedelta(days=2), next_mon + timedelta(days=5), 4, "pending", 0)
    _insert_session(store, user_id, n_exam["id"], next_mon, 7, 15, 90, "planned", None, schedule_version=5)
    _insert_session(store, user_id, n_gym["id"], next_mon + timedelta(days=1), 18, 15, 45, "planned", None, schedule_version=5)
    _insert_session(store, user_id, n_ai["id"], next_mon + timedelta(days=3), 10, 0, 90, "planned", None, schedule_version=5)

    # 8. Notifications & Feedback
    now_utc = datetime.now(timezone.utc)
    demo_notifs = [
        (c_deck["id"], "task_auto_completed", "Completed: Presentation Slide Deck", "Timer finished — task was automatically marked complete (100%).", -120, True),
        (c_viva["id"], "upcoming_task", "Upcoming: Final Viva Q&A Rehearsal", "Scheduled in 15 min (08:00 PM). Review your demo checklist!", -30, False),
        (c_res["id"], "overdue_task", "Overdue / Delayed: Portfolio & LinkedIn Update", "Deadline was yesterday. Open your schedule to reschedule or resume.", -15, False),
        (c_cn["id"], "deadline_approaching", "Deadline Approaching: CN Lab Routing Protocols", "Keep steady daily progress to finish ahead of your exam.", -5, False),
    ]
    for tid, ntype, title, body, mins_ago, is_read in demo_notifs:
        ts = (now_utc + timedelta(minutes=mins_ago)).isoformat()
        row = store.create_notification(
            user_id,
            {
                "task_id": tid,
                "type": ntype,
                "title": title,
                "body": body,
                "scheduled_for": ts,
                "sent_at": ts,
                "dedupe_key": f"demo:{user_id}:{ntype}:{tid}",
                "status": "read" if is_read else "sent",
            },
        )
        if row and is_read:
            store.update_notification(user_id, row["id"], {"read_at": ts})

    store.create_feedback(user_id, {"task_id": c_ml["id"], "rating": 5, "comment": "Automatic timer kept me focused while finishing the Phase 2 report!"})
    store.create_feedback(user_id, {"task_id": c_dsa["id"], "rating": 4, "comment": "Morning study slot suggestions matched my peak focus hours."})

    # 9. Verify reports!
    print("\n=== DEMO ACCOUNT VERIFICATION ===")
    for label, d in [("PREV WEEK (Dec 14-20)", prev_mon), ("CURR WEEK (Dec 21-27)", curr_mon), ("NEXT WEEK (Dec 28-Jan 3)", next_mon)]:
        rep = get_weekly_report(store, user_id, d)
        print(f"\n[{label}] {rep['date_range_label']}")
        print(f"  KPIs: completed={rep['kpis']['tasks_completed']} pending={rep['kpis']['tasks_pending']} delayed={rep['kpis']['tasks_delayed']} goal={rep['kpis']['goal_progress']}")
        print(f"  Daily bars: {[(b['day'], f'{b['completed']}/{b['total']}={b['percent']}%') for b in rep['daily_completion']]}")
        print(f"  Trend: {[(t['label'], t['week_start'], f'{t['percent']}%') for t in rep['weekly_productivity_trend']]}")
        print(f"  Slots: {[(s['bucket'], f'{s['completion_rate']}% (n={s['sample_count']})') for s in rep['top_productive_time_slots']]}")
        print(f"  Insights: {rep['key_insights']}")
        print(f"  Eval: {rep['evaluation_metrics']}")

    print("\n[DAILY TODAY]", get_daily_report(store, user_id, today))
    cat = get_category_report(store, user_id, curr_mon, curr_mon + timedelta(days=6))
    print(f"[CATEGORIES] {cat['total_tasks']} tasks across {len(cat['categories'])} categories")


if __name__ == "__main__":
    seed_demo_account()
