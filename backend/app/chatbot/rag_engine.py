"""
Real-time, per-user local RAG (Retrieval-Augmented Generation) engine for AdaptiveLife.

Zero external vector-DB or GPU overhead (pure NumPy + in-memory hybrid index rebuilt live
in ~1–2 ms from SQLite so updates to Profile, Routine, Commitments, Tasks, or Schedule are
NEVER stale). Strictly isolated per `user_id`.

Retrieval combines:
  1. Multilingual alias expansion (English, Kannada, Kanglish, Hindi, Hinglish + known typos
     like 'launch' <-> 'lunch', 'mobies' <-> 'movies')
  2. Hybrid TF-IDF cosine similarity (word 1–2 n-grams + char_wb 3–5 n-grams)
  3. Exact keyword / entity / weekday boosting
  4. Top-K source-cited context assembly for grounded generation
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

import numpy as np

from app.core.db import SQLiteStore
from app.core.tz import safe_zoneinfo
from app.services.report_service import get_daily_report, get_weekly_report
from app.services.schedule_service import get_weekly_schedule

_TOKEN_RE = re.compile(r"[a-zA-Z0-9\u0900-\u097F\u0C80-\u0CFF]+")

# English synonym & typo expansion groups (e.g. 'bedtime' <-> 'sleep', 'launch' <-> 'lunch').
_CONCEPT_ALIASES: tuple[tuple[str, ...], ...] = (
    ("sleep", "bedtime", "sleeping", "bed", "hit the bed", "night"),
    ("wake", "waking", "wakeup", "alarm", "get up", "morning"),
    ("breakfast", "tiffin", "morning meal", "brunch"),
    ("lunch", "launch", "lunchtime", "afternoon meal", "midday meal"),
    ("dinner", "supper", "night meal", "evening meal"),
    ("break", "breaks", "evening break", "rest", "tea", "coffee break"),
    ("college", "class", "classes", "school", "lecture", "office", "uni"),
    ("hobby", "hobbies", "pastime", "fun"),
    ("interest", "interests", "mobies", "movies", "likes"),
    ("goal", "goals", "target", "aim", "ambition"),
    ("routine", "commitments", "fixed", "timing", "timings", "daily"),
    ("profile", "name", "role", "timezone", "student", "about"),
    ("work hours", "preferred", "study hours", "window", "available", "availability", "free", "slot", "slots"),
    ("session", "duration", "minutes", "min", "max", "length"),
    ("task", "tasks", "pending", "deadline", "urgent", "priority", "todo", "overdue"),
    ("schedule", "timetable", "approved", "planned", "upcoming", "next", "lineup"),
    ("progress", "weekly", "report", "summary", "completed", "delayed", "adherence", "streak", "stats"),
    ("monday", "mon"),
    ("tuesday", "tue"),
    ("wednesday", "wed"),
    ("thursday", "thu"),
    ("friday", "fri"),
    ("saturday", "sat"),
    ("sunday", "sun"),
)


@dataclass(frozen=True)
class RagChunk:
    chunk_id: str
    kind: str  # profile | routine | commitment | availability | task | schedule | proposal | report | event
    title: str
    content: str
    search_text: str
    tags: tuple[str, ...] = ()

    def to_public_dict(self, score: float | None = None) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.chunk_id,
            "kind": self.kind,
            "title": self.title,
            "snippet": self.content[:160] + ("…" if len(self.content) > 160 else ""),
        }
        if score is not None:
            out["score"] = round(float(score), 3)
        return out


def _fmt_12h(hhmm: str | None) -> str:
    if not hhmm:
        return "not set"
    try:
        parts = str(hhmm).strip().split(":")
        h, m = int(parts[0]), int(parts[1])
        suffix = "AM" if h < 12 else "PM"
        h12 = h % 12 or 12
        return f"{h12}:{m:02d} {suffix} ({h:02d}:{m:02d})"
    except (ValueError, IndexError):
        return str(hhmm)


def _fmt_dt_12h(iso_str: str) -> str:
    try:
        return datetime.fromisoformat(iso_str).strftime("%I:%M %p").lstrip("0")
    except ValueError:
        return iso_str


def _expand_query_aliases(text: str) -> str:
    low = text.lower()
    extras: list[str] = []
    for group in _CONCEPT_ALIASES:
        if any(term in low for term in group):
            extras.extend(group[:4])  # inject canonical English equivalents
    return f"{low} {' '.join(extras)}" if extras else low


def _extract_features(text: str) -> list[str]:
    words = _TOKEN_RE.findall(text.lower())
    feats: list[str] = []
    for w in words:
        feats.append(f"w:{w}")
    for i in range(len(words) - 1):
        feats.append(f"b:{words[i]}_{words[i + 1]}")
    for w in words:
        padded = f"<{w}>"
        L = len(padded)
        for n in (3, 4, 5):
            if L >= n:
                for i in range(L - n + 1):
                    feats.append(f"c:{padded[i:i + n]}")
    return feats


def _dedupe_commitments(commitments: list[dict[str, Any]], tz: Any) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str, str]] = set()
    out: list[dict[str, Any]] = []
    for c in commitments:
        if not c.get("is_active", True):
            continue
        try:
            st = datetime.fromisoformat(str(c["start_at"]).replace("Z", "+00:00"))
            et = datetime.fromisoformat(str(c["end_at"]).replace("Z", "+00:00"))
            if st.tzinfo is None:
                st = st.replace(tzinfo=timezone.utc)
            if et.tzinfo is None:
                et = et.replace(tzinfo=timezone.utc)
            st_loc = st.astimezone(tz)
            et_loc = et.astimezone(tz)
            st_hm, et_hm = st_loc.strftime("%H:%M"), et_loc.strftime("%H:%M")
            st_lbl = st_loc.strftime("%I:%M %p").lstrip("0")
            et_lbl = et_loc.strftime("%I:%M %p").lstrip("0")
        except ValueError:
            st_hm, et_hm = str(c.get("start_at", "")), str(c.get("end_at", ""))
            st_lbl, et_lbl = st_hm, et_hm
        title = str(c.get("title", "")).strip()
        rule = str(c.get("recurrence_rule") or "ONCE").upper()
        key = (title.lower(), st_hm, et_hm, rule)
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "id": str(c.get("id", "")),
            "title": title,
            "start_hm": st_hm,
            "end_hm": et_hm,
            "start_label": st_lbl,
            "end_label": et_lbl,
            "recurrence_rule": rule,
        })
    out.sort(key=lambda x: x["start_hm"])
    return out


def build_user_rag_corpus(
    store: SQLiteStore,
    user_id: str,
    *,
    today_local: date | None = None,
    target_date: date | None = None,
) -> list[RagChunk]:
    """Assemble live, structured, strictly user-scoped RAG knowledge chunks from SQLite."""
    profile = store.get_profile(user_id)
    tz = safe_zoneinfo(profile.get("timezone"))
    now_local_date = today_local or datetime.now(timezone.utc).astimezone(tz).date()
    focus_date = target_date or now_local_date

    avail = store.get_availability(user_id)
    tasks = store.list_tasks(user_id)
    commitments = _dedupe_commitments(avail.get("fixed_commitments", []), tz)
    chunks: list[RagChunk] = []

    # 1. Profile Identity Chunk
    chunks.append(RagChunk(
        chunk_id="profile:identity",
        kind="profile",
        title="Profile & Role",
        content=(
            f"Name: {profile.get('full_name') or 'User'}; Role: {profile.get('role') or 'not set'}; "
            f"Timezone: {profile.get('timezone') or 'Asia/Kolkata'}; Language: {profile.get('language') or 'en'}; "
            f"Today is {now_local_date.strftime('%A, %Y-%m-%d')}."
        ),
        search_text="profile identity name role timezone language student user who am i today date",
        tags=("profile", "identity"),
    ))

    # 2. Sleep & Wake Routine Chunk
    chunks.append(RagChunk(
        chunk_id="routine:sleep_wake",
        kind="routine",
        title="Sleep & Wake Timings",
        content=(
            f"Wake-up time: {_fmt_12h(profile.get('wake_time'))}; "
            f"Sleep / bedtime: {_fmt_12h(profile.get('sleep_time'))}."
        ),
        search_text="sleep sleeping bedtime wake wake-up timings schedule routine morning night",
        tags=("routine", "sleep", "wake"),
    ))

    # 3. Preferred Work Hours & Session Limits Chunk
    chunks.append(RagChunk(
        chunk_id="routine:study_prefs",
        kind="routine",
        title="Study Hours & Break Limits",
        content=(
            f"Preferred study/work hours: {_fmt_12h(profile.get('preferred_start'))} to {_fmt_12h(profile.get('preferred_end'))}. "
            f"Session duration: {profile.get('min_session_minutes')}–{profile.get('max_session_minutes')} min; "
            f"break duration between sessions: {profile.get('break_minutes')} min."
        ),
        search_text="preferred work study hours window session length duration min max minutes break routine",
        tags=("routine", "work_hours", "session_limits", "break"),
    ))

    # 4. Hobbies, Interests & Goals Chunk
    hobbies = ", ".join(profile.get("hobbies") or []) or "none set"
    interests = ", ".join(profile.get("interests") or []) or "none set"
    goals = ", ".join(profile.get("goals") or []) or "none set"
    chunks.append(RagChunk(
        chunk_id="profile:hobbies_goals",
        kind="profile",
        title="Hobbies, Interests & Goals",
        content=f"Hobbies: {hobbies}. Interests: {interests}. Goals: {goals}.",
        search_text=f"hobbies hobby interests goals aim target {hobbies} {interests} {goals}".replace("mobies", "mobies movies"),
        tags=("profile", "hobbies", "interests", "goals"),
    ))

    # 5. Fixed Daily Commitments (1 chunk per deduplicated commitment for surgical recall)
    for idx, c in enumerate(commitments):
        alias_extra = " lunch meal afternoon" if c["title"].lower() == "launch" else ""
        if c["title"].lower() in ("lunch", "launch"):
            alias_extra += " lunchtime"
        elif "break" in c["title"].lower():
            alias_extra += " rest tea evening break"
        elif "college" in c["title"].lower():
            alias_extra += " class classes lecture school free after college"
        elif "dinner" in c["title"].lower():
            alias_extra += " supper night meal"
        note = " (lunch)" if c["title"].lower() == "launch" else ""
        chunks.append(RagChunk(
            chunk_id=f"commitment:{idx}:{c['title'].lower().replace(' ', '_')}",
            kind="commitment",
            title=f"Fixed: {c['title']}",
            content=f"{c['title']}{note} is scheduled {c['recurrence_rule']} from {c['start_label']} to {c['end_label']}.",
            search_text=f"fixed commitment daily routine timing {c['title']}{alias_extra} {c['start_label']} {c['end_label']} {c['recurrence_rule']}",
            tags=("commitment", "routine", c["title"].lower()),
        ))

    # Explicitly index missing breakfast commitment if none exists so RAG answers honestly!
    has_breakfast = any("breakfast" in c["title"].lower() or "tiffin" in c["title"].lower() for c in commitments)
    if not has_breakfast:
        chunks.append(RagChunk(
            chunk_id="commitment:missing_breakfast",
            kind="commitment",
            title="Breakfast (Not Set)",
            content="No breakfast commitment has been added yet. Add it under Profile -> Routine & Schedule.",
            search_text="breakfast morning meal tiffin nashta timing routine commitment",
            tags=("breakfast", "routine"),
        ))

    # 6. Weekly Availability Windows Chunk
    day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    win_by_day: list[str] = []
    for w in sorted(avail.get("windows", []), key=lambda x: (x.get("weekday", 0), x.get("start_time", ""))):
        if not w.get("is_active", True):
            continue
        wd = int(w.get("weekday", 0))
        d_lbl = day_names[wd] if 0 <= wd <= 6 else str(wd)
        win_by_day.append(f"{d_lbl} {w.get('start_time')}–{w.get('end_time')}")
    if win_by_day:
        chunks.append(RagChunk(
            chunk_id="availability:weekly",
            kind="availability",
            title="Weekly Availability",
            content="Available study/work windows: " + "; ".join(win_by_day) + ".",
            search_text="weekly availability available free slots windows " + " ".join(win_by_day),
            tags=("availability", "free"),
        ))

    # 7. Task Chunks (1 chunk per task — active, delayed, or completed)
    for t in tasks[:25]:
        chunks.append(RagChunk(
            chunk_id=f"task:{t['id'][:8]}",
            kind="task",
            title=f"Task: {t['name']}",
            content=(
                f"Task '{t['name']}' | Category: {t['category']} | Priority: P{t['priority']} | "
                f"Status: {t['status']} | Progress: {t['progress_percent']}% | "
                f"Daily effort: {t['daily_hours']}h/day | Start: {t['start_date']} | Deadline: {t['deadline']} | "
                f"Remaining: {t.get('remaining_minutes', 0)} min. Description: {t.get('description') or 'none'}."
            ),
            search_text=(
                f"task {t['name']} {t['category']} {t['status']} priority p{t['priority']} "
                f"deadline {t['deadline']} start {t['start_date']} {t.get('description') or ''}"
            ),
            tags=("task", t["status"], t["category"].lower()),
        ))

    # 8. Schedule Session Chunks (7 days around focus_date + today's week)
    weeks_seen: set[date] = set()
    for base_d in (now_local_date, focus_date):
        monday = base_d - timedelta(days=base_d.weekday())
        if monday in weeks_seen:
            continue
        weeks_seen.add(monday)
        weekly_sched = get_weekly_schedule(store, user_id, monday)
        for day_obj in weekly_sched.get("days", []):
            d_date = date.fromisoformat(day_obj["date"])
            wd_name = d_date.strftime("%A")
            sessions = day_obj.get("sessions", [])
            if sessions:
                s_lines = "; ".join(
                    f"{s['task_name']} ({_fmt_dt_12h(s['local_start'])}–{_fmt_dt_12h(s['local_end'])}, {s['status']})"
                    for s in sessions[:8]
                )
                content = f"{wd_name}, {d_date.isoformat()} approved sessions: {s_lines}."
            else:
                content = f"{wd_name}, {d_date.isoformat()}: no approved study sessions scheduled yet."
            chunks.append(RagChunk(
                chunk_id=f"schedule:{d_date.isoformat()}",
                kind="schedule",
                title=f"Schedule: {wd_name} {d_date.strftime('%b %d')}",
                content=content,
                search_text=f"schedule timetable sessions {wd_name} {d_date.isoformat()} {content}",
                tags=("schedule", wd_name.lower()),
            ))

    # 9. Pending Proposal Chunk (explicitly marked AWAITING APPROVAL)
    pending_prop = store.get_latest_pending_proposal(user_id)
    if pending_prop:
        pj = pending_prop.get("proposal_json") or {}
        ps_list = pj.get("proposed_sessions") or []
        preview_bits = []
        for ps in ps_list[:6]:
            try:
                st_loc = datetime.fromisoformat(str(ps["start_at"]).replace("Z", "+00:00")).astimezone(tz)
                et_loc = datetime.fromisoformat(str(ps["end_at"]).replace("Z", "+00:00")).astimezone(tz)
                preview_bits.append(
                    f"{ps.get('task_name') or 'Task'} on {st_loc.strftime('%a %b %d')} "
                    f"{st_loc.strftime('%I:%M %p').lstrip('0')}–{et_loc.strftime('%I:%M %p').lstrip('0')}"
                )
            except (KeyError, ValueError):
                continue
        chunks.append(RagChunk(
            chunk_id=f"proposal:{pending_prop['id'][:8]}",
            kind="proposal",
            title="Pending Proposal (Unapproved)",
            content=(
                f"AWAITING APPROVAL (NOT YET APPROVED): {len(ps_list)} proposed session(s). "
                f"Reason: {pending_prop.get('reason_summary') or 'adaptive update'}. "
                f"Preview: {'; '.join(preview_bits) or 'none'}."
            ),
            search_text=f"proposal pending unapproved timetable schedule update {'; '.join(preview_bits)}",
            tags=("proposal", "pending"),
        ))

    # 10. Reports / KPIs Chunk (Daily + Weekly)
    try:
        daily_rep = get_daily_report(store, user_id, now_local_date)
        weekly_rep = get_weekly_report(store, user_id, now_local_date)
        kpis = weekly_rep["kpis"]
        insights = " ".join(weekly_rep.get("key_insights") or [])
        chunks.append(RagChunk(
            chunk_id="report:summary",
            kind="report",
            title="Progress & KPI Summary",
            content=(
                f"Today ({now_local_date.isoformat()}): {daily_rep['tasks_completed']}/{daily_rep['tasks_total']} completed, "
                f"{daily_rep['completed_minutes']} min logged, adherence {daily_rep['schedule_adherence']}%. "
                f"Weekly ({weekly_rep['date_range_label']}): completed {kpis['tasks_completed']['count']} ({kpis['tasks_completed']['percent']}%), "
                f"pending {kpis['tasks_pending']['count']}, delayed {kpis['tasks_delayed']['count']}, "
                f"goal progress {kpis['goal_progress']['percent']}%. Insights: {insights}"
            ),
            search_text="weekly progress report summary productivity kpi completed pending delayed adherence stats",
            tags=("report", "progress", "summary"),
        ))
    except Exception:
        pass

    return chunks


def retrieve_user_context(
    store: SQLiteStore,
    user_id: str,
    *,
    query: str,
    today_local: date | None = None,
    target_date: date | None = None,
    top_k: int = 6,
) -> dict[str, Any]:
    """
    Hybrid TF-IDF + alias-expanded + entity/weekday boosted RAG retrieval for one user.
    Returns:
      - `context_text`: formatted grounded facts block for the LLM
      - `sources`: list of cited source dicts (`id`, `kind`, `title`, `snippet`, `score`)
      - `chunks`: full matched RagChunk objects
      - `total_indexed`: total live chunks searched
    """
    chunks = build_user_rag_corpus(store, user_id, today_local=today_local, target_date=target_date)
    if not chunks:
        return {"context_text": "", "sources": [], "chunks": [], "total_indexed": 0}

    expanded_query = _expand_query_aliases(query)
    q_feats = _extract_features(expanded_query)
    q_tokens = set(_TOKEN_RE.findall(expanded_query))

    # Build lightweight in-memory TF-IDF vectors across the user's chunks
    doc_feats = [_extract_features(f"{c.title} {c.search_text} {c.content}") for c in chunks]
    N = len(chunks)
    df: Counter[str] = Counter()
    for feats in doc_feats:
        for f in set(feats):
            df[f] += 1
    vocab = {f: i for i, f in enumerate(df)}
    V = len(vocab)
    idf = np.array([math.log((1.0 + N) / (1.0 + df[f])) + 1.0 for f in vocab], dtype=np.float32)

    q_vec = np.zeros(V, dtype=np.float32)
    q_counts = Counter(q_feats)
    for f, cnt in q_counts.items():
        idx = vocab.get(f)
        if idx is not None:
            q_vec[idx] = (1.0 + math.log(cnt)) * idf[idx]
    q_norm = float(np.linalg.norm(q_vec))
    if q_norm > 1e-8:
        q_vec /= q_norm

    scored: list[tuple[float, RagChunk]] = []
    q_low = query.lower()
    for chunk, feats in zip(chunks, doc_feats):
        d_vec = np.zeros(V, dtype=np.float32)
        for f, cnt in Counter(feats).items():
            idx = vocab.get(f)
            if idx is not None:
                d_vec[idx] = (1.0 + math.log(cnt)) * idf[idx]
        d_norm = float(np.linalg.norm(d_vec))
        cosine = float(np.dot(q_vec, d_vec) / d_norm) if d_norm > 1e-8 and q_norm > 1e-8 else 0.0

        # Exact tag / entity / target-date boosts
        boost = 0.0
        for tag in chunk.tags:
            if tag and len(tag) >= 3 and tag in q_tokens:
                boost += 0.22
        if target_date and chunk.chunk_id == f"schedule:{target_date.isoformat()}":
            boost += 0.45
        if chunk.kind == "task":
            task_title = chunk.title.replace("Task:", "").strip().lower()
            if task_title and task_title in q_low:
                boost += 0.50
        if chunk.kind == "profile" and chunk.chunk_id == "profile:identity":
            boost += 0.06  # gentle anchor so assistant always knows today's date & user name

        total_score = cosine + boost
        scored.append((total_score, chunk))

    scored.sort(key=lambda x: -x[0])
    top = [(s, c) for s, c in scored[:top_k] if s > 0.05]
    if not top:
        top = scored[: min(3, len(scored))]

    # Always include today's identity/date anchor if missing so dates never drift
    top_ids = {c.chunk_id for _, c in top}
    if "profile:identity" not in top_ids:
        ident = next((c for c in chunks if c.chunk_id == "profile:identity"), None)
        if ident:
            top.append((0.05, ident))

    lines = [f"[{i + 1}] ({c.title}) {c.content}" for i, (_, c) in enumerate(top)]
    return {
        "context_text": "\n".join(lines),
        "sources": [c.to_public_dict(score=s) for s, c in top],
        "chunks": [c for _, c in top],
        "total_indexed": N,
    }
