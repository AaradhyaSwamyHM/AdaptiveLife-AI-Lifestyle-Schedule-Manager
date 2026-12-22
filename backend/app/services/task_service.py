from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status

from app.core.db import SQLiteStore
from app.models.schemas import TaskActionRequest, TaskCreateRequest, TaskUpdateRequest
from app.services.schedule_service import build_proposal_for_user


def _max_declared_daily_hours(store: SQLiteStore, user_id: str) -> float:
    avail = store.get_availability(user_id)
    windows = [w for w in avail["windows"] if w.get("is_available", True)]
    if not windows:
        profile = store.get_profile(user_id)
        wt = time.fromisoformat(profile.get("wake_time", "06:30")[:5])
        st = time.fromisoformat(profile.get("sleep_time", "23:00")[:5])
        mins = (datetime.combine(date.today(), st) - datetime.combine(date.today(), wt)).total_seconds() / 60
        return max(1.0, round(mins / 60.0, 2))
    by_day: dict[int, float] = {}
    for w in windows:
        st = time.fromisoformat(w["start_time"][:5])
        et = time.fromisoformat(w["end_time"][:5])
        hrs = (datetime.combine(date.today(), et) - datetime.combine(date.today(), st)).total_seconds() / 3600.0
        wd = int(w["weekday"])
        by_day[wd] = by_day.get(wd, 0.0) + max(0.0, hrs)
    return max(by_day.values()) if by_day else 15.0


def create_task_with_proposal(
    store: SQLiteStore,
    user_id: str,
    payload: TaskCreateRequest,
    *,
    trigger_proposal: bool = True,
) -> dict[str, Any]:
    max_daily = _max_declared_daily_hours(store, user_id)
    if payload.daily_hours > max_daily:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Daily hours ({payload.daily_hours}) exceed your declared maximum daily availability ({max_daily:.2f} hrs).",
        )

    active_days = (payload.deadline - payload.start_date).days + 1
    estimated_minutes = max(15, int(round(payload.daily_hours * 60 * active_days)))
    task = store.create_task(
        user_id,
        {
            "name": payload.name.strip(),
            "description": payload.description.strip(),
            "category": payload.category,
            "daily_hours": float(payload.daily_hours),
            "estimated_minutes": estimated_minutes,
            "remaining_minutes": estimated_minutes,
            "start_date": payload.start_date.isoformat(),
            "deadline": payload.deadline.isoformat(),
            "priority": payload.priority,
            "status": "pending",
            "progress_percent": 0,
        },
    )
    store.create_task_event(
        user_id,
        {
            "task_id": task["id"],
            "event_type": "created",
            "new_value": {"name": task["name"], "priority": task["priority"], "deadline": task["deadline"]},
            "note": "Task created",
        },
    )
    proposal = (
        build_proposal_for_user(store, user_id, trigger_reason=f"Added task '{task['name']}'")
        if trigger_proposal
        else None
    )
    return {"task": task, "proposal": proposal}


def update_task_with_proposal(
    store: SQLiteStore, user_id: str, task_id: str, payload: TaskUpdateRequest
) -> dict[str, Any]:
    existing = store.get_task(user_id, task_id)
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")

    updates: dict[str, Any] = {}
    if payload.name is not None:
        updates["name"] = payload.name.strip()
    if payload.description is not None:
        updates["description"] = payload.description.strip()
    if payload.category is not None:
        updates["category"] = payload.category
    if payload.priority is not None:
        updates["priority"] = payload.priority

    new_start = payload.start_date or date.fromisoformat(existing["start_date"])
    new_deadline = payload.deadline or date.fromisoformat(existing["deadline"])
    if new_deadline < new_start:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Deadline cannot precede start date.",
        )

    new_daily = payload.daily_hours if payload.daily_hours is not None else float(existing["daily_hours"])
    max_daily = _max_declared_daily_hours(store, user_id)
    if new_daily > max_daily:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Daily hours ({new_daily}) exceed your declared maximum daily availability ({max_daily:.2f} hrs).",
        )

    if payload.start_date is not None:
        updates["start_date"] = new_start.isoformat()
    if payload.deadline is not None:
        updates["deadline"] = new_deadline.isoformat()
    if payload.daily_hours is not None:
        updates["daily_hours"] = float(new_daily)

    if any(k in updates for k in ("start_date", "deadline", "daily_hours")):
        active_days = (new_deadline - new_start).days + 1
        new_est = max(15, int(round(new_daily * 60 * active_days)))
        completed_mins = max(0, int(existing["estimated_minutes"]) - int(existing["remaining_minutes"]))
        updates["estimated_minutes"] = new_est
        updates["remaining_minutes"] = max(0, new_est - completed_mins)

    if payload.progress_percent is not None:
        updates["progress_percent"] = payload.progress_percent
        est = updates.get("estimated_minutes", existing["estimated_minutes"])
        updates["remaining_minutes"] = max(0, int(round(est * (100 - payload.progress_percent) / 100.0)))
        if payload.progress_percent == 100:
            updates["status"] = "completed"
        elif payload.progress_percent > 0 and existing["status"] == "pending":
            updates["status"] = "in_progress"

    updated = store.update_task(user_id, task_id, updates)
    store.create_task_event(
        user_id,
        {
            "task_id": task_id,
            "event_type": "updated",
            "old_value": {"status": existing["status"], "priority": existing["priority"], "deadline": existing["deadline"]},
            "new_value": updates,
            "note": "Task details updated",
        },
    )
    proposal = build_proposal_for_user(store, user_id, trigger_reason=f"Updated task '{updated['name']}'")  # type: ignore[index]
    return {"task": updated, "proposal": proposal}


def delete_task_with_proposal(store: SQLiteStore, user_id: str, task_id: str) -> dict[str, Any]:
    existing = store.get_task(user_id, task_id)
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")
    now_iso = datetime.now(timezone.utc).isoformat()
    store.update_task(user_id, task_id, {"deleted_at": now_iso})
    store.cancel_task_future_sessions(user_id, task_id, now_iso)
    store.create_task_event(
        user_id,
        {
            "task_id": task_id,
            "event_type": "deleted",
            "old_value": {"status": existing["status"], "name": existing["name"]},
            "note": "Task deleted",
        },
    )
    proposal = build_proposal_for_user(store, user_id, trigger_reason=f"Deleted task '{existing['name']}'")
    return {"deleted": True, "task_id": task_id, "proposal": proposal}


def _compute_timer_totals(task: dict[str, Any], now: datetime) -> tuple[int, int, int, bool]:
    """Return (total_elapsed_sec, target_sec, progress_pct, is_finished)."""
    elapsed = max(0, int(task.get("timer_elapsed_seconds") or 0))
    started_raw = task.get("timer_started_at")
    if started_raw:
        try:
            started_dt = datetime.fromisoformat(str(started_raw).replace("Z", "+00:00"))
            if started_dt.tzinfo is None:
                started_dt = started_dt.replace(tzinfo=timezone.utc)
            elapsed += max(0, int((now - started_dt).total_seconds()))
        except ValueError:
            pass
    est_mins = max(1, int(task.get("estimated_minutes") or 60))
    target_sec = est_mins * 60
    pct = min(100, int(round((elapsed / target_sec) * 100)))
    return elapsed, target_sec, pct, elapsed >= target_sec


def sync_task_timer_state(store: SQLiteStore, user_id: str, task_id: str, now_utc: datetime | None = None) -> dict[str, Any] | None:
    """Sync live running timer progress and auto-complete when dedicated duration finishes."""
    task = store.get_task(user_id, task_id)
    if not task or task["status"] in ("completed", "skipped") or not task.get("timer_started_at"):
        return task
    now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_iso = now.isoformat()
    elapsed, target_sec, pct, finished = _compute_timer_totals(task, now)
    rem_mins = max(0, int((target_sec - elapsed + 59) // 60)) if not finished else 0

    if finished:
        updates: dict[str, Any] = {
            "status": "completed",
            "progress_percent": 100,
            "remaining_minutes": 0,
            "timer_started_at": None,
            "timer_elapsed_seconds": target_sec,
        }
        updated = store.update_task(user_id, task_id, updates)
        for s in store.list_sessions(user_id, statuses=["in_progress"]):
            if s["task_id"] == task_id:
                store.update_session(
                    user_id,
                    s["id"],
                    {"status": "completed", "actual_minutes": max(1, int(round(elapsed / 60.0)))},
                )
        store.cancel_task_future_sessions(user_id, task_id, now_iso)
        store.create_task_event(
            user_id,
            {
                "task_id": task_id,
                "event_type": "auto_completed",
                "old_value": {"status": task["status"], "progress_percent": task["progress_percent"]},
                "new_value": updates,
                "note": "Automatically completed when dedicated task timer ended.",
            },
        )
        notif = store.create_notification(
            user_id,
            {
                "task_id": task_id,
                "type": "task_auto_completed",
                "title": f"Completed: {task['name']}",
                "body": "Timer finished — task was automatically marked complete (100%).",
                "scheduled_for": now_iso,
                "sent_at": now_iso,
                "dedupe_key": f"autocomp:{task_id}",
                "status": "sent",
            },
        )
        if notif:
            from app.services.push_service import send_web_push

            send_web_push(store, user_id, notif)
        return updated

    if pct != int(task.get("progress_percent") or 0) or rem_mins != int(task.get("remaining_minutes") or 0):
        return store.update_task(
            user_id,
            task_id,
            {"progress_percent": pct, "remaining_minutes": rem_mins},
        )
    return task


def perform_task_action(
    store: SQLiteStore, user_id: str, task_id: str, req: TaskActionRequest
) -> dict[str, Any]:
    task = store.get_task(user_id, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")

    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    current_status = task["status"]
    action = req.action

    # Validate transitions (FR-007)
    if current_status == "completed" and action in ("start", "pause", "complete", "delay", "skip"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Task is already completed. Edit the task if you want to reopen it.",
        )

    updates: dict[str, Any] = {}
    delay_until_map: dict[str, datetime] | None = None
    trigger_reason = f"Task '{task['name']}' {action}"
    generate_prop = False

    session = store.get_session(user_id, req.session_id) if req.session_id else None
    if req.session_id and not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule session not found.")

    if action == "start":
        if current_status == "in_progress" and session and session["status"] == "in_progress":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Task session is already in progress.",
            )
        updates["status"] = "in_progress"
        if not task.get("timer_started_at"):
            updates["timer_started_at"] = now_iso
        if session:
            store.update_session(user_id, session["id"], {"status": "in_progress"})

    elif action == "pause":
        elapsed, target_sec, pct, finished = _compute_timer_totals(task, now)
        updates["timer_started_at"] = None
        updates["timer_elapsed_seconds"] = min(target_sec, elapsed)
        updates["progress_percent"] = 100 if finished else pct
        updates["remaining_minutes"] = 0 if finished else max(0, int((target_sec - elapsed + 59) // 60))
        if finished:
            updates["status"] = "completed"
            store.cancel_task_future_sessions(user_id, task_id, now_iso)
            generate_prop = True

    elif action == "sync_timer":
        updated_task = sync_task_timer_state(store, user_id, task_id, now_utc=now)
        proposal = (
            build_proposal_for_user(store, user_id, trigger_reason=f"Timer completed '{task['name']}'")
            if updated_task and updated_task["status"] == "completed"
            else None
        )
        return {"task": updated_task, "proposal": proposal}

    elif action == "complete":
        updates["status"] = "completed"
        updates["progress_percent"] = 100
        updates["remaining_minutes"] = 0
        updates["timer_started_at"] = None
        if session:
            actual = req.actual_minutes if req.actual_minutes is not None else session["planned_minutes"]
            store.update_session(
                user_id,
                session["id"],
                {"status": "completed", "actual_minutes": actual},
            )
            # Mark early completion if actual < planned or finished early
            if actual < session["planned_minutes"]:
                trigger_reason = f"Early completion of '{task['name']}'"
        else:
            # Mark any active/in_progress session for this task completed
            for s in store.list_sessions(user_id, statuses=["in_progress"]):
                if s["task_id"] == task_id:
                    actual = req.actual_minutes if req.actual_minutes is not None else s["planned_minutes"]
                    store.update_session(user_id, s["id"], {"status": "completed", "actual_minutes": actual})
        store.cancel_task_future_sessions(user_id, task_id, now_iso)
        generate_prop = True

    elif action == "delay":
        delay_mins = req.delay_minutes or 30
        elapsed, target_sec, pct, _ = _compute_timer_totals(task, now)
        updates["status"] = "delayed"
        if task.get("timer_started_at"):
            updates["timer_started_at"] = None
            updates["timer_elapsed_seconds"] = min(target_sec, elapsed)
            updates["progress_percent"] = pct
        delay_until_map = {task_id: now + timedelta(minutes=delay_mins)}
        if session and session["status"] in ("planned", "in_progress"):
            store.update_session(user_id, session["id"], {"status": "skipped"})
        trigger_reason = f"Delayed '{task['name']}' by {delay_mins} min"
        generate_prop = True

    elif action == "skip":
        elapsed, target_sec, pct, _ = _compute_timer_totals(task, now)
        updates["status"] = "skipped"
        if task.get("timer_started_at"):
            updates["timer_started_at"] = None
            updates["timer_elapsed_seconds"] = min(target_sec, elapsed)
            updates["progress_percent"] = pct
        if session:
            store.update_session(user_id, session["id"], {"status": "skipped"})
        store.cancel_task_future_sessions(user_id, task_id, now_iso)
        trigger_reason = f"Skipped '{task['name']}'"
        generate_prop = True

    elif action == "update_progress":
        pct = req.progress_percent
        if pct is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="progress_percent is required for update_progress action.",
            )
        est = max(1, int(task["estimated_minutes"]))
        rem = max(0, int(round(est * (100 - pct) / 100.0)))
        updates["progress_percent"] = pct
        updates["remaining_minutes"] = rem
        if pct == 100:
            updates["status"] = "completed"
            store.cancel_task_future_sessions(user_id, task_id, now_iso)
        elif pct > 0 and current_status == "pending":
            updates["status"] = "in_progress"
        generate_prop = True

    updated_task = store.update_task(user_id, task_id, updates)
    store.create_task_event(
        user_id,
        {
            "task_id": task_id,
            "event_type": f"action_{action}",
            "old_value": {"status": current_status, "progress_percent": task["progress_percent"]},
            "new_value": updates,
            "note": req.reason or trigger_reason,
        },
    )

    proposal = (
        build_proposal_for_user(
            store, user_id, trigger_reason=trigger_reason, delay_until_map=delay_until_map
        )
        if generate_prop
        else None
    )
    return {"task": updated_task, "proposal": proposal}
