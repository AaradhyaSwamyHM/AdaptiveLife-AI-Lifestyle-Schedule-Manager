from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from app.core.db import SQLiteStore
from app.core.tz import safe_zoneinfo
from app.scheduler.engine import compute_learning_stats


def _parse_dt(val: str) -> datetime:
    dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def get_daily_report(store: SQLiteStore, user_id: str, target_date: date) -> dict[str, Any]:
    profile = store.get_profile(user_id)
    tz = safe_zoneinfo(profile.get("timezone"))
    day_start = datetime.combine(target_date, time(0, 0), tzinfo=tz).astimezone(timezone.utc)
    day_end = datetime.combine(target_date, time(23, 59, 59), tzinfo=tz).astimezone(timezone.utc)

    tasks = store.list_tasks(user_id)
    sessions = store.list_sessions(user_id, from_ts=day_start.isoformat(), to_ts=day_end.isoformat())
    active_sessions = [s for s in sessions if s.get("status") != "cancelled"]

    planned_sessions = len(active_sessions)
    completed_sessions = sum(1 for s in active_sessions if s["status"] == "completed")
    skipped_sessions = sum(1 for s in active_sessions if s["status"] == "skipped")
    planned_minutes = sum(int(s["planned_minutes"]) for s in active_sessions)
    completed_minutes = sum(
        int(s.get("actual_minutes") or s["planned_minutes"])
        for s in active_sessions
        if s["status"] == "completed"
    )

    due_or_active_tasks = [
        t
        for t in tasks
        if date.fromisoformat(t["start_date"]) <= target_date <= date.fromisoformat(t["deadline"])
        or date.fromisoformat(t["deadline"]) == target_date
    ]
    completed_tasks = sum(1 for t in due_or_active_tasks if t["status"] == "completed")
    delayed_tasks = sum(
        1
        for t in due_or_active_tasks
        if t["status"] == "delayed"
        or (t["status"] not in ("completed", "skipped") and date.fromisoformat(t["deadline"]) < target_date)
    )
    pending_tasks = max(0, len(due_or_active_tasks) - completed_tasks - delayed_tasks)

    adherence = round((completed_sessions / planned_sessions) * 100) if planned_sessions else 0

    with_actual = [s for s in active_sessions if s["status"] == "completed" and s.get("actual_minutes") is not None]
    overrun_count = sum(1 for s in with_actual if int(s["actual_minutes"]) > int(s["planned_minutes"]))
    overrun_rate = round((overrun_count / len(with_actual)) * 100) if with_actual else 0

    return {
        "date": target_date.isoformat(),
        "timezone": profile.get("timezone", "Asia/Kolkata"),
        "tasks_total": len(due_or_active_tasks),
        "tasks_completed": completed_tasks,
        "tasks_pending": pending_tasks,
        "tasks_delayed": delayed_tasks,
        "sessions_planned": planned_sessions,
        "sessions_completed": completed_sessions,
        "sessions_skipped": skipped_sessions,
        "planned_minutes": planned_minutes,
        "completed_minutes": completed_minutes,
        "schedule_adherence": adherence,
        "task_overrun_rate": overrun_rate,
    }


def _compute_week_summary(
    tasks: list[dict[str, Any]], sessions: list[dict[str, Any]], tz: ZoneInfo, monday: date
) -> dict[str, Any]:
    sunday = monday + timedelta(days=6)
    week_tasks = [
        t
        for t in tasks
        if date.fromisoformat(t["start_date"]) <= sunday and date.fromisoformat(t["deadline"]) >= monday
    ]
    today_local = datetime.now(timezone.utc).astimezone(tz).date()
    completed = [t for t in week_tasks if t["status"] == "completed"]
    delayed = [
        t
        for t in week_tasks
        if t["status"] == "delayed"
        or (
            t["status"] not in ("completed", "skipped")
            and date.fromisoformat(t["deadline"]) < min(today_local, sunday + timedelta(days=1))
        )
    ]
    delayed_ids = {t["id"] for t in delayed}
    pending = [t for t in week_tasks if t["status"] not in ("completed", "skipped") and t["id"] not in delayed_ids]
    total = len(week_tasks)

    completed_pct = round((len(completed) / total) * 100) if total else 0
    pending_pct = round((len(pending) / total) * 100) if total else 0
    delayed_pct = round((len(delayed) / total) * 100) if total else 0

    if total:
        avg_progress = round(sum(int(t.get("progress_percent", 0)) for t in week_tasks) / total)
    else:
        avg_progress = 0

    # Daily task/session completion bars Mon..Sun
    daily_bars: list[dict[str, Any]] = []
    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    for i in range(7):
        d = monday + timedelta(days=i)
        day_sess = [
            s
            for s in sessions
            if s.get("status") != "cancelled" and _parse_dt(s["start_at"]).astimezone(tz).date() == d
        ]
        if day_sess:
            comp_s = sum(1 for s in day_sess if s["status"] == "completed")
            pct = round((comp_s / len(day_sess)) * 100)
            daily_bars.append({"day": day_names[i], "date": d.isoformat(), "percent": pct, "completed": comp_s, "total": len(day_sess)})
        else:
            day_tasks = [t for t in week_tasks if date.fromisoformat(t["deadline"]) == d]
            comp_t = sum(1 for t in day_tasks if t["status"] == "completed")
            pct = round((comp_t / len(day_tasks)) * 100) if day_tasks else 0
            daily_bars.append({"day": day_names[i], "date": d.isoformat(), "percent": pct, "completed": comp_t, "total": len(day_tasks)})

    return {
        "total": total,
        "completed_count": len(completed),
        "completed_percent": completed_pct,
        "pending_count": len(pending),
        "pending_percent": pending_pct,
        "delayed_count": len(delayed),
        "delayed_percent": delayed_pct,
        "goal_progress_percent": avg_progress,
        "daily_bars": daily_bars,
        "delayed_tasks": delayed,
    }


def get_weekly_report(store: SQLiteStore, user_id: str, week_start: date) -> dict[str, Any]:
    profile = store.get_profile(user_id)
    tz = safe_zoneinfo(profile.get("timezone"))
    monday = week_start - timedelta(days=week_start.weekday())
    sunday = monday + timedelta(days=6)
    prev_monday = monday - timedelta(days=7)

    tasks = store.list_tasks(user_id)
    sessions = store.list_sessions(user_id)

    cur = _compute_week_summary(tasks, sessions, tz, monday)
    prev = _compute_week_summary(tasks, sessions, tz, prev_monday)
    delta_progress = cur["goal_progress_percent"] - prev["goal_progress_percent"]

    # 4-week trailing productivity trend (W1..W4)
    trend: list[dict[str, Any]] = []
    for idx, offset in enumerate([21, 14, 7, 0], start=1):
        wk = monday - timedelta(days=offset)
        wk_sum = _compute_week_summary(tasks, sessions, tz, wk)
        trend.append(
            {
                "label": f"W{idx}",
                "week_start": wk.isoformat(),
                "percent": wk_sum["goal_progress_percent"],
            }
        )

    # Top productive time slots computed from session history
    task_cat = {t["id"]: t["category"] for t in tasks}
    enriched_hist = [{**s, "category": task_cat.get(s.get("task_id") or "", "Other")} for s in sessions]
    learning = compute_learning_stats(
        enriched_hist,
        tz=tz,
        learning_enabled=bool(profile.get("learning_enabled", True)),
        learning_reset_at=profile.get("learning_reset_at"),
    )

    # Compute raw bucket completion percentages in this week or history
    week_start_utc = datetime.combine(monday, time(0, 0), tzinfo=tz).astimezone(timezone.utc)
    week_end_utc = datetime.combine(sunday, time(23, 59, 59, 999999), tzinfo=tz).astimezone(timezone.utc)
    week_sessions = [
        s
        for s in sessions
        if s.get("status") != "cancelled" and week_start_utc <= _parse_dt(s["start_at"]) <= week_end_utc
    ]

    slot_buckets = {
        "morning": {"label": "Morning (6 AM - 12 PM)", "comp": 0, "tot": 0},
        "afternoon": {"label": "Afternoon (12 PM - 5 PM)", "comp": 0, "tot": 0},
        "evening": {"label": "Evening (5 PM - 10 PM)", "comp": 0, "tot": 0},
    }
    for s in week_sessions:
        if s["status"] not in ("completed", "skipped"):
            continue
        hr = _parse_dt(s["start_at"]).astimezone(tz).hour
        key = "morning" if 5 <= hr < 12 else ("afternoon" if 12 <= hr < 17 else "evening")
        slot_buckets[key]["tot"] += 1
        if s["status"] == "completed":
            slot_buckets[key]["comp"] += 1

    top_slots = []
    for key, info in slot_buckets.items():
        if info["tot"] > 0:
            rate = round((info["comp"] / info["tot"]) * 100)
        elif learning["bucket_rates"].get(key) is not None:
            rate = int(learning["bucket_rates"][key])
        else:
            rate = 0
        top_slots.append(
            {
                "bucket": key,
                "label": info["label"],
                "completion_rate": rate,
                "sample_count": info["tot"],
            }
        )

    # Evaluation metrics (PRD Section 15)
    scheduled_due = [s for s in week_sessions if s["status"] in ("completed", "skipped", "planned", "in_progress")]
    completed_sess = [s for s in week_sessions if s["status"] == "completed"]
    adherence = round((len(completed_sess) / len(scheduled_due)) * 100) if scheduled_due else 0
    with_actual = [s for s in completed_sess if s.get("actual_minutes") is not None]
    overruns = sum(1 for s in with_actual if int(s["actual_minutes"]) > int(s["planned_minutes"]))
    overrun_rate = round((overruns / len(with_actual)) * 100) if with_actual else 0

    # Key insights grounded strictly in real database data
    insights: list[str] = []
    if cur["total"] == 0:
        insights.append("No tasks fall within this week yet. Add tasks to start tracking weekly insights.")
    else:
        if prev["total"] > 0:
            direction = "increased" if delta_progress >= 0 else "decreased"
            insights.append(
                f"Goal progress {direction} by {abs(delta_progress)}% compared to last week ({prev['goal_progress_percent']}% -> {cur['goal_progress_percent']}%)."
            )
        else:
            insights.append(f"Overall goal progress for this week is {cur['goal_progress_percent']}% across {cur['total']} tasks.")

        active_days = [b for b in cur["daily_bars"] if b["total"] > 0]
        if active_days:
            best_day = max(active_days, key=lambda b: b["percent"])
            if best_day["percent"] > 0:
                insights.append(f"Strongest completion day was {best_day['day']} ({best_day['percent']}%).")
            else:
                insights.append("No scheduled sessions have been completed yet this week — start a task timer to build momentum.")

        if cur["delayed_count"] > 0:
            delayed_cats = sorted({t["category"] for t in cur["delayed_tasks"]})
            insights.append(
                f"{cur['delayed_count']} task(s) were delayed, mainly in {', '.join(delayed_cats[:2])}."
            )
        else:
            insights.append("Zero delayed tasks recorded in this week.")

    return {
        "week_start": monday.isoformat(),
        "week_end": sunday.isoformat(),
        "date_range_label": f"{monday.strftime('%d %b %Y')} - {sunday.strftime('%d %b %Y')}",
        "kpis": {
            "tasks_completed": {"count": cur["completed_count"], "percent": cur["completed_percent"]},
            "tasks_pending": {"count": cur["pending_count"], "percent": cur["pending_percent"]},
            "tasks_delayed": {"count": cur["delayed_count"], "percent": cur["delayed_percent"]},
            "goal_progress": {"percent": cur["goal_progress_percent"], "delta_percent": delta_progress},
        },
        "daily_completion": cur["daily_bars"],
        "task_distribution": {
            "total": cur["total"],
            "completed": cur["completed_count"],
            "pending": cur["pending_count"],
            "delayed": cur["delayed_count"],
        },
        "weekly_productivity_trend": trend,
        "key_insights": insights,
        "top_productive_time_slots": top_slots,
        "learning_evidence": {
            "enabled": learning["enabled"],
            "evidence_count": learning["evidence_count"],
            "evidence_window_start": learning["evidence_window_start"],
        },
        "evaluation_metrics": {
            "schedule_adherence": adherence,
            "task_overrun_rate": overrun_rate,
            "task_completion_rate": cur["completed_percent"],
            "session_sample_count": len(scheduled_due),
        },
    }


def get_category_report(store: SQLiteStore, user_id: str, from_date: date, to_date: date) -> dict[str, Any]:
    tasks = store.list_tasks(user_id)
    filtered = [
        t
        for t in tasks
        if date.fromisoformat(t["start_date"]) <= to_date and date.fromisoformat(t["deadline"]) >= from_date
    ]
    by_cat: dict[str, dict[str, Any]] = {}
    for t in filtered:
        cat = t["category"]
        entry = by_cat.setdefault(
            cat,
            {
                "category": cat,
                "task_count": 0,
                "completed_count": 0,
                "estimated_minutes": 0,
                "completed_minutes": 0,
                "completion_rate": 0,
            },
        )
        entry["task_count"] += 1
        est = int(t["estimated_minutes"])
        rem = int(t["remaining_minutes"])
        entry["estimated_minutes"] += est
        entry["completed_minutes"] += max(0, est - rem)
        if t["status"] == "completed":
            entry["completed_count"] += 1

    categories = []
    for entry in by_cat.values():
        entry["completion_rate"] = (
            round((entry["completed_count"] / entry["task_count"]) * 100) if entry["task_count"] else 0
        )
        categories.append(entry)
    categories.sort(key=lambda c: (-c["task_count"], c["category"]))

    return {
        "from_date": from_date.isoformat(),
        "to_date": to_date.isoformat(),
        "total_tasks": len(filtered),
        "categories": categories,
    }
