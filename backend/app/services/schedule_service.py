from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status

from app.core.db import SQLiteStore
from app.core.tz import safe_zoneinfo
from app.scheduler.engine import generate_schedule_proposal


def _parse_dt(val: str) -> datetime:
    dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def build_proposal_for_user(
    store: SQLiteStore,
    user_id: str,
    *,
    trigger_reason: str = "Adaptive schedule update",
    horizon_days: int = 7,
    delay_until_map: dict[str, datetime] | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    profile = store.get_profile(user_id)
    avail = store.get_availability(user_id)
    tasks = store.list_tasks(user_id)
    sessions = store.list_sessions(user_id)

    proposal_payload = generate_schedule_proposal(
        tasks=tasks,
        availability_windows=avail["windows"],
        fixed_commitments=avail["fixed_commitments"],
        current_schedule=sessions,
        history=sessions,
        profile=profile,
        now_utc=now_utc,
        horizon_days=horizon_days,
        trigger_reason=trigger_reason,
        delay_until_map=delay_until_map,
    )

    expires_at = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()
    reason_summary = "; ".join(proposal_payload["reason_codes"]) or trigger_reason
    stored = store.create_proposal(
        user_id,
        {
            "based_on_version": proposal_payload["based_on_version"],
            "proposal_json": proposal_payload,
            "reason_summary": reason_summary,
            "expires_at": expires_at,
        },
    )

    return _format_proposal_response(stored)


def _format_proposal_response(row: dict[str, Any]) -> dict[str, Any]:
    pj = row["proposal_json"]
    return {
        "proposal_id": row["id"],
        "status": row["status"],
        "based_on_version": row["based_on_version"],
        "reason_summary": row["reason_summary"],
        "created_at": row["created_at"],
        "expires_at": row["expires_at"],
        "approved_at": row.get("approved_at"),
        "trigger_reason": pj.get("trigger_reason", ""),
        "changes": pj.get("changes", []),
        "proposed_sessions": pj.get("proposed_sessions", []),
        "unchanged_count": pj.get("unchanged_count", 0),
        "reason_codes": pj.get("reason_codes", []),
        "unallocated_work": pj.get("unallocated_work", []),
        "unallocated_minutes": pj.get("unallocated_minutes", 0),
        "learning_evidence": pj.get("learning_evidence", {}),
        "requires_approval": True,
    }


def approve_proposal_for_user(store: SQLiteStore, user_id: str, proposal_id: str) -> dict[str, Any]:
    row = store.get_proposal(user_id, proposal_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule proposal not found.")
    if row["status"] != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Proposal is already {row['status']} and cannot be approved.",
        )
    expires_at = _parse_dt(row["expires_at"])
    if datetime.now(timezone.utc) > expires_at:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Proposal has expired. Please generate a new schedule proposal.",
        )

    pj = row["proposal_json"]
    try:
        new_version = store.commit_proposal_sessions(
            user_id=user_id,
            proposal_id=proposal_id,
            expected_version=int(row["based_on_version"]),
            proposed_sessions=pj.get("proposed_sessions", []),
            preserved_session_ids=set(pj.get("preserved_session_ids", [])),
        )
    except ValueError as exc:
        if "VERSION_CONFLICT" in str(exc):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Schedule changed after this proposal was generated. Please regenerate and review the latest proposal.",
            ) from exc
        raise

    # Create a notification recording timetable update
    store.create_notification(
        user_id,
        {
            "type": "timetable_changed",
            "title": "Schedule Updated",
            "body": f"Approved schedule version {new_version} with {len(pj.get('proposed_sessions', []))} planned sessions.",
            "scheduled_for": datetime.now(timezone.utc).isoformat(),
            "sent_at": datetime.now(timezone.utc).isoformat(),
            "dedupe_key": f"timetable_changed:v{new_version}",
            "status": "sent",
        },
    )

    updated = store.get_proposal(user_id, proposal_id)
    assert updated is not None
    res = _format_proposal_response(updated)
    res["new_schedule_version"] = new_version
    return res


def reject_proposal_for_user(store: SQLiteStore, user_id: str, proposal_id: str) -> dict[str, Any]:
    row = store.get_proposal(user_id, proposal_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule proposal not found.")
    if row["status"] != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Proposal is already {row['status']}.",
        )
    updated = store.reject_proposal(user_id, proposal_id)
    assert updated is not None
    return _format_proposal_response(updated)


def get_daily_schedule(store: SQLiteStore, user_id: str, target_date: date) -> dict[str, Any]:
    profile = store.get_profile(user_id)
    tz = safe_zoneinfo(profile.get("timezone"))
    day_start_utc = datetime.combine(target_date, time(0, 0), tzinfo=tz).astimezone(timezone.utc)
    day_end_utc = datetime.combine(target_date, time(23, 59, 59), tzinfo=tz).astimezone(timezone.utc)

    sessions = store.list_sessions(
        user_id, from_ts=day_start_utc.isoformat(), to_ts=day_end_utc.isoformat()
    )
    tasks = store.list_tasks(user_id)
    task_map = {t["id"]: t for t in tasks}
    avail = store.get_availability(user_id)

    enriched_sessions: list[dict[str, Any]] = []
    for s in sessions:
        if s.get("status") == "cancelled":
            continue
        t = task_map.get(s.get("task_id") or "")
        st_local = _parse_dt(s["start_at"]).astimezone(tz)
        et_local = _parse_dt(s["end_at"]).astimezone(tz)
        if st_local.date() != target_date and et_local.date() != target_date:
            continue
        enriched_sessions.append(
            {
                **s,
                "task_name": t["name"] if t else "Fixed / Custom Block",
                "category": t["category"] if t else "Other",
                "priority": t["priority"] if t else 3,
                "task_status": t["status"] if t else s["status"],
                "progress_percent": t["progress_percent"] if t else 0,
                "local_start": st_local.isoformat(),
                "local_end": et_local.isoformat(),
            }
        )

    # Active fixed commitments falling on target_date
    commitments_today: list[dict[str, Any]] = []
    for c in avail["fixed_commitments"]:
        if not c.get("is_active", True):
            continue
        c_st = _parse_dt(c["start_at"]).astimezone(tz)
        c_et = _parse_dt(c["end_at"]).astimezone(tz)
        rule = (c.get("recurrence_rule") or "").upper()
        matches = (
            c_st.date() == target_date
            or rule == "DAILY"
            or (rule == "WEEKLY" and c_st.weekday() == target_date.weekday())
        )
        if matches:
            occ_st = datetime.combine(target_date, c_st.time(), tzinfo=tz)
            occ_et = occ_st + (c_et - c_st)
            commitments_today.append(
                {
                    "id": c["id"],
                    "title": c["title"],
                    "local_start": occ_st.isoformat(),
                    "local_end": occ_et.isoformat(),
                    "recurrence_rule": c.get("recurrence_rule"),
                    "source": "fixed",
                }
            )

    local_today = datetime.now(timezone.utc).astimezone(tz).date()
    overdue_tasks = [
        t
        for t in tasks
        if t["status"] not in ("completed", "skipped")
        and (date.fromisoformat(t["deadline"]) < local_today or t["status"] == "delayed")
    ]

    pending_proposal = store.get_latest_pending_proposal(user_id)

    return {
        "date": target_date.isoformat(),
        "timezone": profile.get("timezone", "Asia/Kolkata"),
        "schedule_version": profile.get("schedule_version", 1),
        "sessions": enriched_sessions,
        "fixed_commitments": commitments_today,
        "overdue_tasks": overdue_tasks,
        "pending_proposal": _format_proposal_response(pending_proposal) if pending_proposal else None,
    }


def get_weekly_schedule(store: SQLiteStore, user_id: str, week_start: date) -> dict[str, Any]:
    # Normalize to Monday if caller passes any date
    monday = week_start - timedelta(days=week_start.weekday())
    days = [get_daily_schedule(store, user_id, monday + timedelta(days=i)) for i in range(7)]
    return {
        "week_start": monday.isoformat(),
        "week_end": (monday + timedelta(days=6)).isoformat(),
        "days": days,
    }
