from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler

from app.core.db import SQLiteStore, get_store
from app.core.logging_config import get_logger
from app.core.tz import safe_zoneinfo

logger = get_logger(__name__)

_scheduler: BackgroundScheduler | None = None


def _parse_dt(val: str) -> datetime:
    dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def is_in_quiet_hours(local_dt: datetime, settings: dict[str, Any]) -> bool:
    qs_str = settings.get("quiet_start", "23:00")
    qe_str = settings.get("quiet_end", "06:30")
    try:
        qs = time.fromisoformat(qs_str[:5])
        qe = time.fromisoformat(qe_str[:5])
    except ValueError:
        return False
    cur = local_dt.time()
    if qs == qe:
        return False
    if qs < qe:
        return qs <= cur < qe
    # Spans midnight (e.g., 23:00 .. 06:30)
    return cur >= qs or cur < qe


def evaluate_user_reminders(
    store: SQLiteStore,
    user_id: str,
    now_utc: datetime | None = None,
) -> list[dict[str, Any]]:
    """
    Evaluate upcoming sessions, starting sessions, missed sessions, approaching deadlines,
    and overdue tasks for one user. Uses strict dedupe_key and quiet hours.
    Never marks a task completed when its scheduled time passes.
    """
    now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    profile = store.get_profile(user_id)
    notif_settings = profile.get("notification_settings") or {}
    if not notif_settings.get("enabled", True):
        return []

    tz = safe_zoneinfo(profile.get("timezone"))
    local_now = now.astimezone(tz)
    quiet = is_in_quiet_hours(local_now, notif_settings)
    urgent_during_quiet = bool(notif_settings.get("urgent_during_quiet", True))
    lead_minutes = int(notif_settings.get("lead_minutes", 15))
    cat_toggles: dict[str, bool] = notif_settings.get("categories") or {}
    type_toggles: dict[str, bool] = notif_settings.get("types") or {}

    from app.services.push_service import send_web_push

    # Flush any previously queued (quiet-hours held or snoozed) notifications now due
    queued_items = store.list_notifications(user_id, status="queued")
    for q_item in queued_items:
        try:
            sched_dt = _parse_dt(str(q_item.get("scheduled_for") or ""))
        except ValueError:
            continue
        if sched_dt <= now and (not quiet or (q_item.get("type") in ("starting_now", "overdue_task", "deadline_approaching") and urgent_during_quiet)):
            updated_q = store.update_notification(
                user_id,
                q_item["id"],
                {"status": "sent", "sent_at": now.isoformat()},
            )
            if updated_q:
                send_web_push(store, user_id, updated_q)

    tasks = store.list_tasks(user_id)
    # Auto-complete any active task whose dedicated timer has reached 100%
    from app.services.task_service import sync_task_timer_state
    for t_item in tasks:
        if t_item.get("timer_started_at") and t_item["status"] not in ("completed", "skipped"):
            sync_task_timer_state(store, user_id, t_item["id"], now_utc=now)
    tasks = store.list_tasks(user_id)
    task_map = {t["id"]: t for t in tasks}
    sessions = store.list_sessions(user_id)
    created: list[dict[str, Any]] = []

    def _emit(
        *,
        task_id: str | None,
        notif_type: str,
        title: str,
        body: str,
        dedupe_key: str,
        is_urgent: bool = False,
        category: str | None = None,
    ) -> None:
        if category and cat_toggles.get(category) is False:
            return
        if type_toggles.get(notif_type) is False:
            return
        status = "queued" if (quiet and not (is_urgent and urgent_during_quiet)) else "sent"
        sent_at = None if status == "queued" else now.isoformat()
        row = store.create_notification(
            user_id,
            {
                "task_id": task_id,
                "type": notif_type,
                "title": title,
                "body": body,
                "scheduled_for": now.isoformat(),
                "sent_at": sent_at,
                "dedupe_key": dedupe_key,
                "status": status,
            },
        )
        if row:
            created.append(row)
            if status == "sent":
                send_web_push(store, user_id, row)

    # 1. Session-based reminders
    for s in sessions:
        t = task_map.get(s.get("task_id") or "")
        if not t or t["status"] in ("completed", "skipped"):
            continue
        st = _parse_dt(s["start_at"])
        et = _parse_dt(s["end_at"])
        diff_start_min = (st - now).total_seconds() / 60.0
        diff_end_min = (now - et).total_seconds() / 60.0

        if s["status"] == "planned":
            if 0 < diff_start_min <= lead_minutes:
                _emit(
                    task_id=t["id"],
                    notif_type="upcoming_task",
                    title=f"Upcoming: {t['name']}",
                    body=f"Scheduled in {max(1, round(diff_start_min))} min ({st.astimezone(tz).strftime('%I:%M %p')}).",
                    dedupe_key=f"upcoming:{s['id']}:{st.date().isoformat()}",
                    category=t["category"],
                )
            elif -2 <= diff_start_min <= 0:
                _emit(
                    task_id=t["id"],
                    notif_type="starting_now",
                    title=f"Starting Now: {t['name']}",
                    body=f"Your {s['planned_minutes']}-minute session is starting now.",
                    dedupe_key=f"starting:{s['id']}:{st.date().isoformat()}",
                    is_urgent=True,
                    category=t["category"],
                )

        if s["status"] in ("planned", "in_progress") and diff_end_min >= 5:
            _emit(
                task_id=t["id"],
                notif_type="missed_session",
                title=f"Progress Check: {t['name']}",
                body="This scheduled block has passed. Open the task to resume its timer or reschedule.",
                dedupe_key=f"missed:{s['id']}",
                category=t["category"],
            )

    # 2. Deadline approaching & overdue task alerts
    local_today = local_now.date()
    for t in tasks:
        if t["status"] in ("completed", "skipped"):
            continue
        dl = date.fromisoformat(t["deadline"])
        days_left = (dl - local_today).days
        if days_left in (0, 1):
            when_str = "today" if days_left == 0 else "tomorrow"
            _emit(
                task_id=t["id"],
                notif_type="deadline_approaching",
                title=f"Deadline Approaching: {t['name']}",
                body=f"Due {when_str} ({dl.isoformat()}). Remaining effort: {t['remaining_minutes']} min.",
                dedupe_key=f"deadline:{t['id']}:{local_today.isoformat()}",
                is_urgent=(days_left == 0),
                category=t["category"],
            )
        elif days_left < 0 or t["status"] == "delayed":
            _emit(
                task_id=t["id"],
                notif_type="overdue_task",
                title=f"Overdue / Delayed: {t['name']}",
                body=f"Deadline was {dl.isoformat()}. Open your schedule to reschedule or update progress.",
                dedupe_key=f"overdue:{t['id']}:{local_today.isoformat()}",
                is_urgent=True,
                category=t["category"],
            )

    return created


def run_reminder_sweep() -> None:
    try:
        store = get_store()
        for uid in store.list_all_user_ids():
            evaluate_user_reminders(store, uid)
    except Exception:
        logger.exception("Reminder worker sweep failed.")


def start_reminder_worker() -> None:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        return
    _scheduler = BackgroundScheduler(timezone="UTC")
    _scheduler.add_job(run_reminder_sweep, "interval", seconds=60, id="reminder_sweep", replace_existing=True)
    _scheduler.start()
    logger.info("APScheduler reminder worker started.")


def stop_reminder_worker() -> None:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        _scheduler.shutdown(wait=False)
        _scheduler = None
        logger.info("APScheduler reminder worker stopped.")
