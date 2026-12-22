from __future__ import annotations

import math
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from app.core.tz import safe_zoneinfo

DEFAULT_WEIGHTS = {
    "urgency": 0.35,
    "priority": 0.30,
    "fit": 0.20,
    "preference": 0.10,
    "learning": 0.05,
}


@dataclass(frozen=True)
class TimeInterval:
    start: datetime  # UTC-aware
    end: datetime  # UTC-aware

    @property
    def minutes(self) -> int:
        return max(0, int((self.end - self.start).total_seconds() // 60))


@dataclass
class TaskChunk:
    chunk_index: int
    task_id: str
    task_name: str
    category: str
    priority: int
    start_date: date
    deadline: date
    required_minutes: int
    earliest_start: datetime  # UTC-aware


def _parse_iso_dt(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_date(value: Any) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    return date.fromisoformat(str(value)[:10])


def _parse_hhmm(value: str) -> time:
    return time.fromisoformat(value[:5])


def get_time_bucket(local_dt: datetime) -> str:
    hour = local_dt.hour
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 17:
        return "afternoon"
    return "evening"


def subtract_intervals(base: list[TimeInterval], blockers: list[TimeInterval]) -> list[TimeInterval]:
    """Subtract blocking intervals from base intervals without overlaps."""
    result = sorted([iv for iv in base if iv.end > iv.start], key=lambda x: (x.start, x.end))
    for block in sorted([b for b in blockers if b.end > b.start], key=lambda x: (x.start, x.end)):
        next_result: list[TimeInterval] = []
        for iv in result:
            if block.end <= iv.start or block.start >= iv.end:
                next_result.append(iv)
            else:
                if block.start > iv.start:
                    next_result.append(TimeInterval(iv.start, block.start))
                if block.end < iv.end:
                    next_result.append(TimeInterval(block.end, iv.end))
        result = next_result
    return result


def compute_learning_stats(
    history: list[dict[str, Any]],
    tz: ZoneInfo,
    learning_enabled: bool = True,
    learning_reset_at: str | None = None,
    min_observations: int = 3,
) -> dict[str, Any]:
    """Compute Laplace/Beta-smoothed completion rates per time bucket and category."""
    if not learning_enabled:
        return {
            "enabled": False,
            "evidence_count": 0,
            "evidence_window_start": learning_reset_at,
            "bucket_scores": {"morning": 0.5, "afternoon": 0.5, "evening": 0.5},
            "bucket_rates": {"morning": None, "afternoon": None, "evening": None},
            "category_bucket_scores": {},
        }

    reset_dt = _parse_iso_dt(learning_reset_at) if learning_reset_at else None
    bucket_counts: dict[str, list[int]] = {
        "morning": [0, 0],
        "afternoon": [0, 0],
        "evening": [0, 0],
    }
    cat_bucket_counts: dict[tuple[str, str], list[int]] = {}
    evidence_count = 0
    earliest_seen: str | None = None

    for sess in history:
        status = sess.get("status")
        if status not in ("completed", "skipped"):
            continue
        start_dt = _parse_iso_dt(sess["start_at"])
        if reset_dt and start_dt < reset_dt:
            continue
        if earliest_seen is None or start_dt.isoformat() < earliest_seen:
            earliest_seen = start_dt.isoformat()
        local_start = start_dt.astimezone(tz)
        bucket = get_time_bucket(local_start)
        is_completed = 1 if status == "completed" else 0
        bucket_counts[bucket][0] += is_completed
        bucket_counts[bucket][1] += 1
        cat = sess.get("category") or "Other"
        pair = (bucket, cat)
        if pair not in cat_bucket_counts:
            cat_bucket_counts[pair] = [0, 0]
        cat_bucket_counts[pair][0] += is_completed
        cat_bucket_counts[pair][1] += 1
        evidence_count += 1

    bucket_scores: dict[str, float] = {}
    bucket_rates: dict[str, int | None] = {}
    for b, (comp, tot) in bucket_counts.items():
        if tot < min_observations:
            bucket_scores[b] = 0.5
            bucket_rates[b] = None if tot == 0 else round((comp / tot) * 100)
        else:
            bucket_scores[b] = round((comp + 1.0) / (tot + 2.0), 4)
            bucket_rates[b] = round((comp / tot) * 100)

    cat_bucket_scores: dict[str, float] = {}
    for (b, cat), (comp, tot) in cat_bucket_counts.items():
        if tot >= min_observations:
            cat_bucket_scores[f"{b}:{cat}"] = round((comp + 1.0) / (tot + 2.0), 4)

    return {
        "enabled": True,
        "evidence_count": evidence_count,
        "evidence_window_start": learning_reset_at or earliest_seen,
        "bucket_scores": bucket_scores,
        "bucket_rates": bucket_rates,
        "category_bucket_scores": cat_bucket_scores,
    }


def split_remaining_effort(
    tasks: list[dict[str, Any]],
    min_session: int,
    max_session: int,
    tz: ZoneInfo,
    now_utc: datetime,
    delay_until_map: dict[str, datetime] | None = None,
) -> list[TaskChunk]:
    """Split each active task's remaining minutes into feasible session chunks."""
    chunks: list[TaskChunk] = []
    delays = delay_until_map or {}

    for t in tasks:
        if t.get("deleted_at") is not None:
            continue
        if t.get("status") in ("completed", "skipped"):
            continue
        remaining = int(t.get("remaining_minutes", 0))
        if remaining <= 0:
            continue

        start_d = _parse_date(t["start_date"])
        deadline_d = _parse_date(t["deadline"])
        if deadline_d < start_d:
            continue

        start_local_dt = datetime.combine(start_d, time(0, 0), tzinfo=tz).astimezone(timezone.utc)
        earliest = max(now_utc, start_local_dt)
        if t["id"] in delays:
            earliest = max(earliest, delays[t["id"]])

        # Preferred chunk size is bounded by [min_session, max_session]
        # Avoid tiny leftover tails below min_session when remaining >= min_session
        piece_lengths: list[int] = []
        if remaining <= max_session:
            piece_lengths.append(remaining)
        else:
            rem = remaining
            while rem > 0:
                if rem <= max_session:
                    piece_lengths.append(rem)
                    break
                if rem - max_session < min_session:
                    # Split evenly into two balanced chunks >= min_session
                    first = math.ceil(rem / 2)
                    second = rem - first
                    piece_lengths.append(first)
                    if second > 0:
                        piece_lengths.append(second)
                    break
                piece_lengths.append(max_session)
                rem -= max_session

        for idx, length in enumerate(piece_lengths):
            chunks.append(
                TaskChunk(
                    chunk_index=idx,
                    task_id=t["id"],
                    task_name=t["name"],
                    category=t.get("category", "Other"),
                    priority=int(t["priority"]),
                    start_date=start_d,
                    deadline=deadline_d,
                    required_minutes=length,
                    earliest_start=earliest,
                )
            )
    return chunks


def _build_daily_availability(
    availability_windows: list[dict[str, Any]],
    profile: dict[str, Any],
    tz: ZoneInfo,
    start_day: date,
    end_day: date,
    now_utc: datetime,
) -> list[TimeInterval]:
    """Expand weekly availability windows clipped by profile wake/sleep times and now_utc."""
    wake_t = _parse_hhmm(profile.get("wake_time", "06:30"))
    sleep_t = _parse_hhmm(profile.get("sleep_time", "23:00"))
    if sleep_t <= wake_t:
        sleep_t = time(23, 59)

    by_weekday: dict[int, list[tuple[time, time]]] = {d: [] for d in range(7)}
    for w in availability_windows:
        if not w.get("is_available", True):
            continue
        wd = int(w["weekday"])
        if 0 <= wd <= 6:
            st = _parse_hhmm(w["start_time"])
            et = _parse_hhmm(w["end_time"])
            if et > st:
                by_weekday[wd].append((st, et))

    intervals: list[TimeInterval] = []
    cur_day = start_day
    while cur_day <= end_day:
        wd = cur_day.weekday()
        day_windows = by_weekday.get(wd, [])
        for st, et in day_windows:
            eff_st = max(st, wake_t)
            eff_et = min(et, sleep_t)
            if eff_et <= eff_st:
                continue
            utc_start = datetime.combine(cur_day, eff_st, tzinfo=tz).astimezone(timezone.utc)
            utc_end = datetime.combine(cur_day, eff_et, tzinfo=tz).astimezone(timezone.utc)
            if utc_end <= now_utc:
                continue
            clipped_start = max(utc_start, now_utc)
            if utc_end > clipped_start:
                intervals.append(TimeInterval(clipped_start, utc_end))
        cur_day += timedelta(days=1)

    return sorted(intervals, key=lambda x: (x.start, x.end))


def _expand_fixed_commitments(
    commitments: list[dict[str, Any]],
    tz: ZoneInfo,
    start_day: date,
    end_day: date,
) -> list[TimeInterval]:
    """Convert fixed commitments (including simple DAILY/WEEKLY recurrence) to UTC intervals."""
    blocks: list[TimeInterval] = []
    for c in commitments:
        if not c.get("is_active", True):
            continue
        st = _parse_iso_dt(c["start_at"])
        et = _parse_iso_dt(c["end_at"])
        if et <= st:
            continue
        rule = (c.get("recurrence_rule") or "").upper()
        if rule == "DAILY":
            local_st = st.astimezone(tz)
            dur = et - st
            cur = start_day
            while cur <= end_day:
                occ_st = datetime.combine(cur, local_st.time(), tzinfo=tz).astimezone(timezone.utc)
                blocks.append(TimeInterval(occ_st, occ_st + dur))
                cur += timedelta(days=1)
        elif rule == "WEEKLY":
            local_st = st.astimezone(tz)
            dur = et - st
            cur = start_day
            while cur <= end_day:
                if cur.weekday() == local_st.weekday():
                    occ_st = datetime.combine(cur, local_st.time(), tzinfo=tz).astimezone(timezone.utc)
                    blocks.append(TimeInterval(occ_st, occ_st + dur))
                cur += timedelta(days=1)
        else:
            blocks.append(TimeInterval(st, et))
    return blocks


def compute_score(
    chunk: TaskChunk,
    slot: TimeInterval,
    profile: dict[str, Any],
    tz: ZoneInfo,
    learning_stats: dict[str, Any],
) -> tuple[float, dict[str, float], list[str]]:
    """Calculate the transparent weighted heuristic score (PRD 7.2)."""
    local_start = slot.start.astimezone(tz)
    local_end = (slot.start + timedelta(minutes=chunk.required_minutes)).astimezone(tz)
    slot_date = local_start.date()

    days_to_deadline = max(1, (chunk.deadline - slot_date).days + 1)
    urgency = min(1.0, 1.0 / days_to_deadline)
    priority = (chunk.priority - 1) / 4.0
    fit = min(1.0, slot.minutes / max(1, chunk.required_minutes))

    pref_start = _parse_hhmm(profile.get("preferred_start", "08:00"))
    pref_end = _parse_hhmm(profile.get("preferred_end", "21:00"))
    if local_start.time() >= pref_start and local_end.time() <= pref_end:
        preference = 1.0
    else:
        preference = 0.5

    bucket = get_time_bucket(local_start)
    cat_key = f"{bucket}:{chunk.category}"
    learning = float(
        learning_stats["category_bucket_scores"].get(
            cat_key, learning_stats["bucket_scores"].get(bucket, 0.5)
        )
    )

    score = (
        DEFAULT_WEIGHTS["urgency"] * urgency
        + DEFAULT_WEIGHTS["priority"] * priority
        + DEFAULT_WEIGHTS["fit"] * fit
        + DEFAULT_WEIGHTS["preference"] * preference
        + DEFAULT_WEIGHTS["learning"] * learning
    )

    reasons: list[str] = []
    if urgency >= 0.5:
        reasons.append("Deadline urgency")
    if chunk.priority >= 4:
        reasons.append(f"High priority ({chunk.priority}/5)")
    if preference == 1.0:
        reasons.append("Preferred productive window")
    if learning > 0.58:
        reasons.append(f"Strong {bucket} completion history")
    if not reasons:
        reasons.append("Balanced fit within available capacity")

    components = {
        "urgency": round(urgency, 4),
        "priority": round(priority, 4),
        "fit": round(fit, 4),
        "preference": round(preference, 4),
        "learning": round(learning, 4),
    }
    return round(score, 6), components, reasons


def generate_schedule_proposal(
    *,
    tasks: list[dict[str, Any]],
    availability_windows: list[dict[str, Any]],
    fixed_commitments: list[dict[str, Any]],
    current_schedule: list[dict[str, Any]],
    history: list[dict[str, Any]],
    profile: dict[str, Any],
    now_utc: datetime | None = None,
    horizon_days: int = 7,
    trigger_reason: str = "Adaptive schedule optimization",
    delay_until_map: dict[str, datetime] | None = None,
) -> dict[str, Any]:
    """
    Pure deterministic heuristic scheduler (PRD Section 7).
    Does NOT mutate persisted state; returns a versioned proposal for explicit user approval.
    """
    now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    # Round `now` up to the next minute to keep session timestamps clean
    if now.second > 0 or now.microsecond > 0:
        now = (now + timedelta(minutes=1)).replace(second=0, microsecond=0)

    tz = safe_zoneinfo(profile.get("timezone"))
    local_today = now.astimezone(tz).date()
    max_deadline = local_today + timedelta(days=horizon_days - 1)
    for t in tasks:
        if t.get("deleted_at") is None and t.get("status") not in ("completed", "skipped"):
            d = _parse_date(t["deadline"])
            if d > max_deadline and d <= local_today + timedelta(days=21):
                max_deadline = d

    min_session = int(profile.get("min_session_minutes", 25))
    max_session = int(profile.get("max_session_minutes", 90))
    break_minutes = int(profile.get("break_minutes", 10))

    # 1. Preserve completed, elapsed, and currently in-progress sessions
    protected_sessions: list[dict[str, Any]] = []
    protected_ids: set[str] = set()
    protected_intervals: list[TimeInterval] = []
    old_future_planned: list[dict[str, Any]] = []

    for sess in current_schedule:
        status = sess.get("status")
        st = _parse_iso_dt(sess["start_at"])
        et = _parse_iso_dt(sess["end_at"])
        is_protected = (
            status == "completed"
            or status == "in_progress"
            or (status == "planned" and st < now and et > now)  # elapsed/started active block
            or (status == "planned" and et <= now)
            or sess.get("source") == "fixed"
        )
        if is_protected:
            protected_sessions.append(sess)
            protected_ids.add(sess["id"])
            if status in ("completed", "in_progress", "planned") and et > now:
                protected_intervals.append(TimeInterval(max(st, now), et))
        elif status == "planned" and st >= now:
            old_future_planned.append(sess)

    # 2. Build free slots across planning horizon
    base_avail = _build_daily_availability(
        availability_windows, profile, tz, local_today, max_deadline, now
    )
    commitment_blocks = _expand_fixed_commitments(fixed_commitments, tz, local_today, max_deadline)
    free_slots = subtract_intervals(base_avail, commitment_blocks + protected_intervals)

    # 3. Learning stats from historical completions
    task_category_map = {t["id"]: t.get("category", "Other") for t in tasks}
    enriched_history = [
        {**h, "category": task_category_map.get(h.get("task_id", ""), "Other")}
        for h in history
    ]
    learning_stats = compute_learning_stats(
        enriched_history,
        tz=tz,
        learning_enabled=bool(profile.get("learning_enabled", True)),
        learning_reset_at=profile.get("learning_reset_at"),
    )

    # 4. Split remaining effort into candidate chunks
    chunks = split_remaining_effort(
        tasks, min_session=min_session, max_session=max_session, tz=tz, now_utc=now, delay_until_map=delay_until_map
    )

    # 5. Iterative best-(chunk, slot) assignment respecting hard constraints
    unassigned_chunks = list(chunks)
    assigned_sessions: list[dict[str, Any]] = []
    task_names = {t["id"]: t["name"] for t in tasks}

    while unassigned_chunks and free_slots:
        best_choice: tuple[float, int, int, TimeInterval, dict[str, float], list[str]] | None = None

        for c_idx, chunk in enumerate(unassigned_chunks):
            deadline_end_utc = datetime.combine(chunk.deadline, time(23, 59, 59), tzinfo=tz).astimezone(timezone.utc)
            for s_idx, slot in enumerate(free_slots):
                # Clip slot by earliest_start and deadline
                eff_start = max(slot.start, chunk.earliest_start)
                eff_end = min(slot.end, deadline_end_utc)
                eff_minutes = int((eff_end - eff_start).total_seconds() // 60)
                if eff_minutes < chunk.required_minutes:
                    continue

                eff_slot = TimeInterval(eff_start, eff_end)
                score, components, reasons = compute_score(chunk, eff_slot, profile, tz, learning_stats)

                # Deterministic ranking key: higher score, earlier deadline, higher priority, earlier slot start, chunk index
                rank_key = (
                    score,
                    -chunk.deadline.toordinal(),
                    chunk.priority,
                    -int(eff_start.timestamp()),
                    -chunk.chunk_index,
                )
                if best_choice is None:
                    best_choice = (score, c_idx, s_idx, eff_slot, components, reasons)
                    best_rank = rank_key
                else:
                    if rank_key > best_rank:
                        best_choice = (score, c_idx, s_idx, eff_slot, components, reasons)
                        best_rank = rank_key

        if best_choice is None:
            break

        best_score, c_idx, s_idx, eff_slot, components, reasons = best_choice
        chunk = unassigned_chunks.pop(c_idx)
        orig_slot = free_slots.pop(s_idx)

        sess_start = eff_slot.start
        sess_end = sess_start + timedelta(minutes=chunk.required_minutes)

        assigned_sessions.append(
            {
                "id": str(uuid.uuid4()),
                "task_id": chunk.task_id,
                "task_name": chunk.task_name,
                "category": chunk.category,
                "priority": chunk.priority,
                "start_at": sess_start.isoformat(),
                "end_at": sess_end.isoformat(),
                "planned_minutes": chunk.required_minutes,
                "status": "planned",
                "source": "scheduler",
                "score": best_score,
                "score_components": components,
                "reasons": reasons,
            }
        )

        # Return remaining parts of orig_slot (leaving configured break after placed session)
        if sess_start > orig_slot.start:
            left = TimeInterval(orig_slot.start, sess_start)
            if left.minutes > 0:
                free_slots.append(left)
        after_break = sess_end + timedelta(minutes=break_minutes)
        if orig_slot.end > after_break:
            right = TimeInterval(after_break, orig_slot.end)
            if right.minutes > 0:
                free_slots.append(right)
        free_slots.sort(key=lambda x: (x.start, x.end))

    assigned_sessions.sort(key=lambda s: s["start_at"])

    # 6. Collect unallocated effort with clear reasons & suggested next date
    unallocated_by_task: dict[str, dict[str, Any]] = {}
    for chunk in unassigned_chunks:
        entry = unallocated_by_task.setdefault(
            chunk.task_id,
            {
                "task_id": chunk.task_id,
                "task_name": chunk.task_name,
                "unallocated_minutes": 0,
                "deadline": chunk.deadline.isoformat(),
                "reason": "Insufficient available capacity before deadline without overlapping fixed commitments.",
                "suggested_next_date": (chunk.deadline + timedelta(days=1)).isoformat(),
            },
        )
        entry["unallocated_minutes"] += chunk.required_minutes

    unallocated_list = list(unallocated_by_task.values())
    total_unallocated_minutes = sum(u["unallocated_minutes"] for u in unallocated_list)

    # 7. Compute readable diff (`changes`) between old_future_planned and assigned_sessions
    changes: list[dict[str, Any]] = []
    old_by_task: dict[str, list[dict[str, Any]]] = {}
    for s in old_future_planned:
        old_by_task.setdefault(s["task_id"], []).append(s)

    new_by_task: dict[str, list[dict[str, Any]]] = {}
    for s in assigned_sessions:
        new_by_task.setdefault(s["task_id"], []).append(s)

    all_changed_task_ids = sorted(set(old_by_task.keys()) | set(new_by_task.keys()))
    for tid in all_changed_task_ids:
        olds = old_by_task.get(tid, [])
        news = new_by_task.get(tid, [])
        max_len = max(len(olds), len(news))
        for i in range(max_len):
            o = olds[i] if i < len(olds) else None
            n = news[i] if i < len(news) else None
            if o and n and o["start_at"] == n["start_at"] and o["end_at"] == n["end_at"]:
                continue
            changes.append(
                {
                    "task_id": tid,
                    "task_name": task_names.get(tid, (n or {}).get("task_name", "Task")),
                    "old_start": o["start_at"] if o else None,
                    "old_end": o["end_at"] if o else None,
                    "new_start": n["start_at"] if n else None,
                    "new_end": n["end_at"] if n else None,
                    "reason": ", ".join(n["reasons"]) if n else "Removed/reallocated due to updated constraints",
                }
            )

    # Determine primary reason codes
    reason_codes = sorted(
        {
            r
            for s in assigned_sessions
            for r in s.get("reasons", [])
        }
    )
    if total_unallocated_minutes > 0:
        reason_codes.append("Insufficient capacity before deadline")

    return {
        "based_on_version": int(profile.get("schedule_version", 1)),
        "generated_at": now.isoformat(),
        "trigger_reason": trigger_reason,
        "proposed_sessions": assigned_sessions,
        "preserved_session_ids": sorted(protected_ids),
        "unchanged_count": len(protected_sessions),
        "changes": changes,
        "reason_codes": reason_codes,
        "unallocated_work": unallocated_list,
        "unallocated_minutes": total_unallocated_minutes,
        "learning_evidence": {
            "enabled": learning_stats["enabled"],
            "evidence_count": learning_stats["evidence_count"],
            "evidence_window_start": learning_stats["evidence_window_start"],
            "bucket_rates": learning_stats["bucket_rates"],
        },
        "requires_approval": True,
    }
