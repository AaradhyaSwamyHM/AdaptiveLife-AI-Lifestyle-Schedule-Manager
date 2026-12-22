"""
TARS — Friendly, English-only Voice & Productivity Assistant for AdaptiveLife.

Features:
  - English mastery across Indian/US/UK/AU accents, grammar, contractions, slang, and ASR typos.
  - Warm, interactive human tone (greetings, gratitude, farewells, humor, motivation, small talk).
  - Full read access via real-time per-user RAG (profile, routine, commitments, availability,
    tasks, approved schedules, pending proposals, daily/weekly reports).
  - Safe timetable modifications (update wake/sleep/work/break times, add/update/remove fixed
    commitments, slot/move a specific task session at an exact time, approve/reject proposals).
  - Every write is confirmation-gated (1-click card OR saying "yes" / "confirm" / "go ahead").
"""
from __future__ import annotations

import random
import re
from datetime import date, datetime, time, timedelta, timezone
from difflib import SequenceMatcher
from typing import Any

from app.chatbot.nlp_model import predict_intent_ml, predict_routine_topic_ml
from app.chatbot.ollama_client import (
    extract_nlu_with_llm,
    generate_grounded_reply,
    get_ollama_status,
)
from app.chatbot.rag_engine import retrieve_user_context
from app.core.db import SQLiteStore
from app.core.tz import safe_zoneinfo
from app.models.schemas import TaskActionRequest, TaskCreateRequest, TaskUpdateRequest
from app.services.report_service import get_daily_report, get_weekly_report
from app.services.schedule_service import (
    approve_proposal_for_user,
    build_proposal_for_user,
    get_daily_schedule,
    get_weekly_schedule,
    reject_proposal_for_user,
)
from app.services.task_service import (
    create_task_with_proposal,
    delete_task_with_proposal,
    perform_task_action,
    update_task_with_proposal,
)

CATEGORY_KEYWORDS = {
    "Academics": ["assignment", "exam", "study", "lecture", "notes", "dsa", "math", "maths", "syllabus", "physics", "chemistry", "science", "revision", "chapter", "homework", "college", "dbms", "os", "exam prep"],
    "Technical Skills": ["python", "coding", "code", "react", "fastapi", "sql", "git", "programming", "java", "javascript", "typescript", "ml", "ai", "algorithm", "leetcode", "debug", "api"],
    "Health & Fitness": ["workout", "gym", "run", "running", "yoga", "walk", "walking", "exercise", "meditation", "sleep", "water", "cycling", "fitness", "health", "cardio"],
    "Projects": ["project", "prototype", "pwa", "mini project", "build", "app", "deploy", "frontend", "backend"],
    "Career Development": ["resume", "interview", "portfolio", "linkedin", "internship", "job", "placement", "aptitude"],
    "Hobbies & Interests": ["music", "reading", "book", "drawing", "chess", "guitar", "hobby", "painting", "singing", "movie"],
    "Daily Routine": ["clean", "cleaning", "groceries", "laundry", "routine", "breakfast", "lunch", "dinner", "cook", "cooking", "errand"],
    "Personal Growth": ["journal", "journaling", "habit", "mindfulness", "reflection", "communication", "speaking"],
}

SUPPORTED_INTENTS = {
    "GREETING",
    "GRATITUDE",
    "FAREWELL",
    "SMALL_TALK",
    "SHOW_WEEKLY_PROGRESS",
    "SHOW_TODAY_SCHEDULE",
    "SHOW_DAILY_ROUTINE",
    "UPDATE_SCHEDULE",
    "RESCHEDULE_TASK",
    "MODIFY_TIMETABLE",
    "PRODUCTIVITY_SUMMARY",
    "ADD_TASK",
    "MODIFY_TASK",
    "DELETE_TASK",
    "MARK_COMPLETE",
    "DELAY_TASK",
    "HELP_FALLBACK",
}

INTENT_RULES: dict[str, list[tuple[str, float]]] = {
    "GREETING": [
        ("good morning", 0.99), ("good afternoon", 0.99), ("good evening", 0.99),
        ("good day", 0.96), ("hey tars", 0.99), ("yo tars", 0.99), ("hello tars", 0.99),
        ("what's up", 0.96), ("whats up", 0.96), ("how's it going", 0.95),
        ("how are you", 0.95), ("how you doing", 0.95), ("hiya", 0.94), ("howdy", 0.94),
        ("morning tars", 0.96), ("hi there", 0.95), ("hey buddy", 0.95), ("hello mate", 0.95),
    ],
    "GRATITUDE": [
        ("thank you", 0.99), ("thanks", 0.97), ("appreciate it", 0.96),
        ("much appreciated", 0.96), ("appreciate your", 0.96), ("cheers", 0.93),
        ("you're the best", 0.97), ("you rock", 0.96), ("lifesaver", 0.95),
        ("nice one", 0.92), ("super helpful", 0.93), ("thx", 0.95),
    ],
    "FAREWELL": [
        ("goodbye", 0.99), ("good night", 0.98), ("see you", 0.97), ("see ya", 0.97),
        ("catch you later", 0.97), ("talk to you later", 0.97), ("take care", 0.95),
        ("gotta go", 0.95), ("heading off", 0.95), ("peace out", 0.96),
        ("have a great day", 0.95), ("call it a day", 0.94), ("later tars", 0.96),
    ],
    "SMALL_TALK": [
        ("humor setting", 0.99), ("humour setting", 0.99), ("who are you", 0.96),
        ("what is your name", 0.97), ("tell me a joke", 0.98), ("are you a robot", 0.95),
        ("feeling tired", 0.95), ("i'm exhausted", 0.95), ("exhausted", 0.90),
        ("overwhelmed", 0.94), ("stressed out", 0.95), ("feeling lazy", 0.94),
        ("motivate me", 0.96), ("need some motivation", 0.96), ("my bad", 0.93),
        ("sorry about that", 0.93), ("you're funny", 0.95), ("no worries", 0.92),
    ],
    "SHOW_WEEKLY_PROGRESS": [
        ("weekly progress", 1.0), ("week progress", 0.95), ("weakly progress", 0.95),
        ("weeky progres", 0.95), ("weekly process", 0.92), ("weekly report", 0.96),
        ("weekly stats", 0.95), ("weekly recap", 0.95), ("this week", 0.78),
        ("week report", 0.92), ("my week", 0.80), ("run me through my week", 0.92),
    ],
    "SHOW_DAILY_ROUTINE": [
        ("daily routine", 0.99), ("my routine", 0.97), ("full routine", 0.99),
        ("wake time", 0.98), ("wake up time", 0.98), ("wake up", 0.92), ("waking timing", 0.97),
        ("sleep time", 0.99), ("sleep timing", 0.99), ("sleep timings", 0.99),
        ("sleeping time", 0.98), ("sleeping schedule", 0.97), ("bedtime", 0.98),
        ("bed time", 0.98), ("hit the bed", 0.95), ("go to bed", 0.95),
        ("breakfast", 0.95), ("lunchtime", 0.97), ("lunch time", 0.97), ("launch time", 0.96),
        ("launch timing", 0.96), ("when is lunch", 0.96), ("when is my lunch", 0.97),
        ("dinner", 0.95), ("supper", 0.94), ("evening break", 0.96), ("break time", 0.94),
        ("break duration", 0.95), ("how long are my breaks", 0.96),
        ("college timing", 0.97), ("college timings", 0.97), ("when is my college", 0.96),
        ("class timing", 0.96), ("fixed commitment", 0.96), ("my commitments", 0.95),
        ("preferred study", 0.95), ("preferred work", 0.95), ("working hours", 0.95),
        ("session length", 0.95), ("session duration", 0.95), ("weekly availability", 0.94),
        ("when am i available", 0.94), ("when am i free", 0.92), ("my hobbies", 0.96),
        ("hobbies", 0.90), ("my hobby", 0.95), ("my interests", 0.96), ("interests", 0.88),
        ("my goals", 0.96), ("goals", 0.86), ("profile details", 0.96), ("my profile", 0.94),
        ("meal timings", 0.96),
    ],
    "SHOW_TODAY_SCHEDULE": [
        ("today's schedule", 0.98), ("today schedule", 0.98), ("today's timetable", 0.98),
        ("today timetable", 0.98), ("today shedule", 0.95), ("daily timetable", 0.95),
        ("what are my tasks", 0.94), ("all my tasks", 0.92), ("show my tasks", 0.94),
        ("list my active tasks", 0.96), ("tasks for today", 0.95), ("todo list", 0.92),
        ("to do list", 0.92), ("upcoming task", 0.92), ("ongoing task", 0.92),
        ("next task", 0.90), ("next session", 0.90), ("on my plate today", 0.92),
        ("lineup for today", 0.92), ("overdue tasks", 0.92), ("what do i have today", 0.92),
        ("pending tasks", 0.92), ("show my timetable", 0.92),
    ],
    "PRODUCTIVITY_SUMMARY": [
        ("productivity summary", 1.0), ("how am i doing", 0.92), ("how is my productivity", 0.95),
        ("daily report", 0.92), ("productivity report", 0.96), ("my performance", 0.90),
        ("adherence score", 0.94), ("overall summary", 0.94), ("daily debrief", 0.94),
        ("give me the rundown", 0.90), ("how productive", 0.94),
    ],
    "MODIFY_TIMETABLE": [
        ("change my sleep", 0.99), ("set my sleep", 0.99), ("set sleep time", 0.99),
        ("set my bedtime", 0.99), ("change bedtime", 0.98), ("change my wake", 0.99),
        ("set my wake", 0.99), ("set wake time", 0.99), ("change break duration", 0.98),
        ("change break to", 0.97), ("update my preferred hours", 0.98), ("set preferred hours", 0.98),
        ("change lunch to", 0.99), ("change lunch time", 0.99), ("move lunch to", 0.99),
        ("change dinner to", 0.99), ("move dinner to", 0.99), ("update dinner to", 0.99),
        ("add breakfast", 0.98), ("add lunch", 0.98), ("add dinner", 0.98), ("add gym", 0.97),
        ("add evening break", 0.98), ("add a break", 0.97), ("block ", 0.85),
        ("remove evening break", 0.99), ("remove dinner", 0.98), ("remove lunch", 0.98),
        ("remove launch", 0.99), ("delete launch", 0.99), ("delete duplicate", 0.99),
        ("remove duplicate", 0.99), ("cancel my break", 0.98), ("remove commitment", 0.97),
        ("delete commitment", 0.97), ("approve the schedule", 0.99), ("approve schedule", 0.99),
        ("approve proposal", 0.99), ("reject the proposal", 0.99), ("reject proposal", 0.99),
        ("cancel proposal", 0.98), ("modify my timetable", 0.98), ("edit my timetable", 0.98),
        ("make a change to my timetable", 0.98),
    ],
    "UPDATE_SCHEDULE": [
        ("update my study schedule", 0.99), ("update my schedule", 0.97), ("update schedule", 0.96),
        ("generate schedule", 0.96), ("generate a new timetable", 0.98), ("generate timetable", 0.96),
        ("recalculate", 0.96), ("re-optimize", 0.96), ("re optimize", 0.96), ("optimize my day", 0.95),
        ("optimize schedule", 0.96), ("build timetable", 0.95), ("plan my day", 0.94),
        ("rebuild my study plan", 0.96), ("refresh my timetable", 0.96), ("fresh timetable", 0.95),
        ("sort out my day", 0.92),
    ],
    "RESCHEDULE_TASK": [
        ("reschedule a task", 0.99), ("reschedule", 0.94), ("re schedule", 0.94), ("reshedule", 0.94),
        ("prepone", 0.94), ("swap my study", 0.92), ("rearrange my tasks", 0.93),
        ("shuffle my task", 0.93), ("change the time of", 0.92),
    ],
    "DELAY_TASK": [
        ("delay", 0.92), ("postpone", 0.94), ("post pone", 0.92), ("push back", 0.95),
        ("push it back", 0.95), ("defer", 0.92), ("running late", 0.88), ("snooze", 0.90),
        ("bump ", 0.82), ("hold off on", 0.88), ("move ", 0.72),
    ],
    "MODIFY_TASK": [
        ("modify task", 0.99), ("modify my task", 0.99), ("edit task", 0.99), ("edit my task", 0.99),
        ("update task", 0.97), ("update my task", 0.97), ("rename ", 0.97), ("change name of", 0.98),
        ("change task name", 0.99), ("change the name of", 0.98), ("change priority", 0.99),
        ("priority to", 0.97), ("priority of", 0.96), ("make it urgent", 0.95), ("set priority", 0.98),
        ("change deadline", 0.99), ("update deadline", 0.99), ("move deadline", 0.98),
        ("set deadline", 0.98), ("deadline to", 0.97), ("due date to", 0.97), ("extend deadline", 0.97),
        ("extend my", 0.94), ("extend ", 0.86), ("update progress", 0.99), ("set progress", 0.99),
        ("change progress", 0.99), ("progress to", 0.97), ("change category", 0.98),
        ("set category", 0.98), ("category to", 0.97), ("change duration", 0.97),
        ("update duration", 0.97), ("set duration", 0.97), ("hours a day", 0.92), ("hours per day", 0.92),
        ("mark as in progress", 0.97), ("start task", 0.95), ("skip task", 0.95), ("skip my", 0.90),
    ],
    "DELETE_TASK": [
        ("delete task", 0.99), ("delete my task", 0.99), ("remove task", 0.99), ("remove my task", 0.99),
        ("delete the task", 0.99), ("drop task", 0.96), ("get rid of task", 0.96),
        ("delete ", 0.84), ("remove ", 0.78),
    ],
    "MARK_COMPLETE": [
        ("finished", 0.92), ("completed", 0.92), ("mark complete", 0.97),
        ("mark as complete", 0.97), ("mark as done", 0.97), ("mark it done", 0.97),
        ("done with", 0.94), ("knocked out", 0.94), ("crushed my", 0.92), ("crushed the", 0.92),
        ("nailed the", 0.90), ("wrapped up", 0.94), ("tick off", 0.94), ("check off", 0.94),
        ("all done with", 0.95), ("sorted my", 0.88), ("i'm done with", 0.94),
    ],
    "ADD_TASK": [
        ("add a task", 0.97), ("add task", 0.97), ("ad task", 0.92), ("at task", 0.90),
        ("create a new task", 0.97), ("create task", 0.97), ("new task", 0.96),
        ("wanna add", 0.95), ("want to add", 0.95), ("lemme add", 0.95),
        ("throw in a task", 0.95), ("jot down a task", 0.95), ("log a new task", 0.95),
        ("schedule a task", 0.94), ("remind me to", 0.86), ("add ", 0.80),
    ],
    "HELP_FALLBACK": [
        ("what can you do", 0.96), ("show commands", 0.95), ("how do i use", 0.94),
        ("what are your features", 0.95), ("help me", 0.90), ("options", 0.85), ("menu", 0.85),
    ],
}

_CONFIRM_WORDS = {"yes", "yeah", "yep", "yup", "sure", "confirm", "confirmed", "approve", "approved", "go ahead", "do it", "sounds good", "apply it", "please do", "ok do it", "okay do it"}
_CANCEL_WORDS = {"no", "nope", "nah", "cancel", "nevermind", "never mind", "stop", "skip it", "abort", "forget it"}

STOPWORDS_FOR_TASK_MATCH = {
    "delay", "postpone", "move", "shift", "put", "slot", "reschedule", "finished", "finish",
    "complete", "completed", "done", "mark", "task", "tasks", "minutes", "minute", "min", "mins",
    "hour", "hours", "hr", "hrs", "evening", "morning", "afternoon", "today", "tomorrow",
    "tonight", "please", "kindly", "the", "my", "this", "that", "with", "for", "and", "by",
    "want", "wanna", "need", "have", "am", "pm", "at", "on", "to", "in", "from", "into",
}

FILLER_ONLY_TASK_NAMES = {
    "i", "me", "my", "we", "you", "it", "this", "that", "to", "a", "an", "the", "want", "wanna",
    "need", "like", "would", "have", "got", "add", "create", "new", "task", "tasks", "work",
    "please", "kindly", "do", "one", "thing", "lemme", "throw", "in", "jot", "down", "log",
}

_WEEKDAY_ALIASES: tuple[tuple[int, tuple[str, ...]], ...] = (
    (0, ("monday", "mon")),
    (1, ("tuesday", "tue", "tues")),
    (2, ("wednesday", "wed")),
    (3, ("thursday", "thu", "thur", "thurs")),
    (4, ("friday", "fri")),
    (5, ("saturday", "sat")),
    (6, ("sunday", "sun")),
)

_ROUTINE_TOPIC_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("sleep", ("sleep", "bedtime", "bed time", "go to bed", "hit the bed")),
    ("wake", ("wake", "waking", "get up", "morning alarm")),
    ("breakfast", ("breakfast", "tiffin", "morning meal", "brunch")),
    ("lunch", ("lunch", "launch", "afternoon meal", "midday meal")),
    ("dinner", ("dinner", "supper", "night meal")),
    ("break", ("evening break", "break time", "break duration", "breaks", "tea break")),
    ("college", ("college", "class timing", "classes", "class time", "office", "school")),
    ("work_hours", ("preferred work", "preferred study", "working hours", "preferred start", "preferred end", "study window")),
    ("session_limits", ("session length", "session duration", "session minutes", "min and max session")),
    ("availability", ("availability", "available", "free windows", "free slots", "when am i free")),
    ("hobbies", ("hobby", "hobbies")),
    ("interests", ("interest", "interests")),
    ("goals", ("goal", "goals")),
    ("profile", ("profile", "about me", "who am i", "my role")),
)

_PENDING_CONFIRM_CACHE: dict[str, dict[str, Any]] = {}


def detect_language(text: str, preferred: str | None = None) -> str:
    return "en"


def _extract_first_name(profile: dict[str, Any]) -> str:
    raw = str(profile.get("full_name") or "").strip()
    return raw.split()[0].title() if raw else "friend"


def _format_12h(hhmm: str | None) -> str:
    if not hhmm:
        return "not set"
    try:
        parts = str(hhmm).strip().split(":")
        h, m = int(parts[0]), int(parts[1])
        suffix = "AM" if h < 12 else "PM"
        h12 = h % 12 or 12
        return f"{h12}:{m:02d} {suffix}"
    except (ValueError, IndexError):
        return str(hhmm)


def _format_dt_12h(iso_str: str) -> str:
    try:
        return datetime.fromisoformat(iso_str).strftime("%I:%M %p").lstrip("0")
    except ValueError:
        return iso_str


def _parse_single_time(token: str) -> time | None:
    """Parse '4 pm', '4:30pm', '11:30 PM', '16:00', '6 am', 'noon', 'midnight'."""
    s = token.strip().lower()
    if s == "noon":
        return time(12, 0)
    if s == "midnight":
        return time(0, 0)
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", s)
    if not m:
        return None
    h = int(m.group(1))
    mn = int(m.group(2) or 0)
    ap = m.group(3)
    if mn >= 60:
        return None
    if ap == "pm" and h < 12:
        h += 12
    elif ap == "am" and h == 12:
        h = 0
    if not (0 <= h <= 23):
        return None
    return time(h, mn)


def _extract_times(text: str) -> list[time]:
    pattern = re.compile(r"\b(\d{1,2}(?::\d{2})?\s*(?:am|pm)|noon|midnight|\d{1,2}:\d{2})\b", re.IGNORECASE)
    found: list[time] = []
    for m in pattern.finditer(text):
        parsed = _parse_single_time(m.group(1))
        if parsed is not None:
            found.append(parsed)
    return found


def _parse_any_date(token: str) -> date | None:
    """Parse YYYY-MM-DD, DD-MM-YYYY, DD/MM/YYYY, DD-MM-YY (including spaces around dashes)."""
    s = re.sub(r"\s*[-/]\s*", "-", token.strip())
    m_iso = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m_iso:
        try:
            return date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
        except ValueError:
            return None
    m_dmy = re.fullmatch(r"(\d{1,2})-(\d{1,2})-(\d{2,4})", s)
    if m_dmy:
        d, mo, y = int(m_dmy.group(1)), int(m_dmy.group(2)), int(m_dmy.group(3))
        if y < 100:
            y += 2000
        try:
            return date(y, mo, d)
        except ValueError:
            return None
    return None


def _extract_target_date(text: str, today_local: date) -> tuple[date, bool]:
    low = text.lower()
    if "day after tomorrow" in low:
        return today_local + timedelta(days=2), True
    if "tomorrow" in low or "tmrw" in low or "tommorow" in low:
        return today_local + timedelta(days=1), True
    if "today" in low or "tonight" in low:
        return today_local, True
    for pat in (r"\b(\d{4}\s*[-/]\s*\d{1,2}\s*[-/]\s*\d{1,2})\b", r"\b(\d{1,2}\s*[-/]\s*\d{1,2}\s*[-/]\s*\d{2,4})\b"):
        m = re.search(pat, low)
        if m:
            parsed = _parse_any_date(m.group(1))
            if parsed:
                return parsed, True
    for idx, names in _WEEKDAY_ALIASES:
        if any(re.search(rf"\b{name}\b", low) for name in names):
            delta = (idx - today_local.weekday()) % 7
            return today_local + timedelta(days=delta or 7), True
    return today_local + timedelta(days=1), False


def _parse_llm_target_date(raw: str | None, today_local: date) -> date | None:
    if not raw:
        return None
    s = str(raw).strip().lower()
    if s == "today":
        return today_local
    if s == "tomorrow":
        return today_local + timedelta(days=1)
    for idx, names in _WEEKDAY_ALIASES:
        if any(n in s for n in names):
            delta = (idx - today_local.weekday()) % 7
            return today_local + timedelta(days=delta or 7)
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def _extract_minutes_from_delay(text: str) -> int:
    low = text.lower()
    m = re.search(r"(\d+)\s*(min|mins|minute|minutes)", low)
    if m:
        return max(5, min(720, int(m.group(1))))
    h = re.search(r"(\d+(?:\.\d+)?)\s*(hr|hrs|hour|hours)", low)
    if h:
        return max(15, min(720, int(round(float(h.group(1)) * 60))))
    if "half an hour" in low or "half hour" in low:
        return 30
    if "an hour" in low or "one hour" in low:
        return 60
    return 30


def _extract_hours(text: str) -> float:
    low = text.lower()
    # Support HH:MM duration syntax (e.g. "01:30", "hours: 02:15", "duration - 00:45")
    hm_m = re.search(r"(?:hours?|duration|daily\s*hours?|time)\s*[:=-]?\s*(\d{1,2}):(\d{2})\b|\b(\d{1,2}):(\d{2})\s*(?:hrs?|hours?)\b", low)
    if hm_m:
        hh = int(hm_m.group(1) or hm_m.group(3))
        mm = int(hm_m.group(2) or hm_m.group(4))
        return max(0.25, min(16.0, round(hh + mm / 60.0, 2)))
    # Support "hours: 1.5", "hrs=2", "daily hours - 1.25"
    kv_h = re.search(r"\b(?:daily\s*hours?|hours?|hrs?|duration)\s*[:=-]\s*(\d+(?:\.\d+)?)\b", low)
    if kv_h:
        return max(0.25, min(16.0, float(kv_h.group(1))))
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:-|\s)?(?:hr|hrs|hour|hours)\b", low)
    if m:
        return max(0.25, min(16.0, float(m.group(1))))
    m2 = re.search(r"(\d+)\s*(?:min|mins|minute|minutes)\b", low)
    if m2:
        return max(0.25, round(int(m2.group(1)) / 60.0, 2))
    if "half an hour" in low or "half hour" in low:
        return 0.5
    if "one and a half" in low or "one and half" in low:
        return 1.5
    for word, val in (("one hour", 1.0), ("an hour", 1.0), ("two hour", 2.0), ("three hour", 3.0)):
        if word in low:
            return val
    return 1.0


def _extract_priority(text: str) -> int:
    low = text.lower()
    # Explicit numeric priority: "priority: 5", "priority - 2", "p1".."p5"
    num_m = re.search(r"\bpriority\s*[:=-]?\s*([1-5])\b|\bp([1-5])\b", low)
    if num_m:
        return int(num_m.group(1) or num_m.group(2))
    # Explicit word priority: "priority:low", "priority - high", "priority=very high"
    word_m = re.search(r"\bpriority\s*[:=-]?\s*(very\s+high|very\s+low|urgent|critical|high|important|medium|normal|moderate|low|lowest)\b", low)
    if word_m:
        val = re.sub(r"\s+", " ", word_m.group(1))
        return {
            "very high": 5, "urgent": 5, "critical": 5,
            "high": 4, "important": 4,
            "medium": 3, "normal": 3, "moderate": 3,
            "low": 2,
            "very low": 1, "lowest": 1,
        }.get(val, 3)
    if any(w in low for w in ("urgent", "critical", "asap", "very high")):
        return 5
    if any(w in low for w in ("high priority", "important", "priority high")):
        return 4
    if any(w in low for w in ("very low", "lowest priority")):
        return 1
    if any(w in low for w in ("low priority", "not urgent", "chill", "whenever", "priority low")):
        return 2
    return 3


def _format_hours_hhmm(hours: float) -> str:
    total_mins = max(1, int(round(float(hours) * 60)))
    return f"{total_mins // 60:02d}:{total_mins % 60:02d}"


def _extract_add_task_fields(message: str, today_local: date) -> dict[str, Any]:
    """
    Robustly parse structured key-value AND natural English ADD_TASK commands:
      - "add task name:sharna priority:low , start date:23-12-2026 end date:24-12-2026 , hours:1.5"
      - "Add task - Study for CN LAB EXAM, Duration - 2hr, Priority - LOW, From 10 - 12 -26 to 1-1-2027"
      - "lemme add python revision 01:30 tomorrow"
    """
    raw = message.strip()
    date_pat = r"(?:\d{4}\s*[-/]\s*\d{1,2}\s*[-/]\s*\d{1,2}|\d{1,2}\s*[-/]\s*\d{1,2}\s*[-/]\s*\d{2,4}|day after tomorrow|tomorrow|today|monday|tuesday|wednesday|thursday|friday|saturday|sunday)"

    # 1. Start & end dates
    start_d: date | None = None
    end_d: date | None = None
    sm = re.search(rf"\bstart(?:\s*date)?\s*[:=-]\s*({date_pat})", raw, re.IGNORECASE)
    em = re.search(rf"\b(?:end(?:\s*date)?|deadline|due(?:\s*date)?)\s*[:=-]\s*({date_pat})", raw, re.IGNORECASE)
    if sm:
        start_d, _ = _extract_target_date(sm.group(1), today_local)
    if em:
        end_d, _ = _extract_target_date(em.group(1), today_local)
    if start_d is None and end_d is None:
        fm = re.search(rf"\bfrom\s+({date_pat})\s+to\s+({date_pat})", raw, re.IGNORECASE)
        if fm:
            start_d, _ = _extract_target_date(fm.group(1), today_local)
            end_d, _ = _extract_target_date(fm.group(2), today_local)
    if end_d is None:
        td, has_exp = _extract_target_date(raw, today_local)
        if has_exp:
            end_d = td
    if start_d is None:
        start_d = today_local
    if end_d is None:
        end_d = max(start_d + timedelta(days=1), today_local + timedelta(days=1))
    if end_d < start_d:
        start_d, end_d = end_d, start_d

    # 2. Task Name — check explicit key-value first ("name:sharna", "task name: ...", "title: ...")
    task_name = ""
    nm = re.search(
        r"\b(?:task\s*name|name|title)\s*[:=-]\s*(.+?)(?=\s*(?:,|;|\bpriority\b|\bstart(?:\s*date)?\b|\bend(?:\s*date)?\b|\bdeadline\b|\bdue\b|\bduration\b|\bdaily\s*hours?\b|\bhours?\b|\bhrs?\b|\bcategory\b|\bfrom\b|$))",
        raw,
        re.IGNORECASE,
    )
    if nm:
        task_name = nm.group(1).strip(" ,.;:-")
    else:
        # Strip leading command phrase + any structured field clauses, keeping the real title intact!
        stripped = re.sub(
            r"(?i)^\s*(?:please\s+|hey\s+tars[, ]+|i\s+want\s+to\s+|wanna\s+|lemme\s+|can\s+you\s+|could\s+you\s+)?(?:add|create|new|schedule|log|jot\s+down|throw\s+in)(?:\s+(?:a|my|the|new))?\s*(?:task(?:\s+to\s+my\s+schedule)?|item)?\s*[:=-]?\s*",
            "",
            raw,
        )
        # Remove structured clauses from the tail
        for clause_pat in (
            rf"(?i)[,;]?\s*\bpriority\s*[:=-]?\s*(?:very\s+high|very\s+low|urgent|critical|high|important|medium|normal|moderate|low|lowest|[1-5])\b",
            rf"(?i)[,;]?\s*\bstart(?:\s*date)?\s*[:=-]?\s*{date_pat}",
            rf"(?i)[,;]?\s*\b(?:end(?:\s*date)?|deadline|due(?:\s*date)?)\s*[:=-]?\s*{date_pat}",
            rf"(?i)[,;]?\s*\bfrom\s+{date_pat}\s+to\s+{date_pat}",
            r"(?i)[,;]?\s*\b(?:daily\s*hours?|hours?|hrs?|duration)\s*[:=-]?\s*\d{1,2}(?::\d{2}|\.\d+)?\s*(?:hrs?|hours?|hr|min|mins|minutes?)?",
            r"(?i)[,;]?\s*\bcategory\s*[:=-]?\s*[a-zA-Z &]+",
            r"(?i)[,;]?\s*\b(?:tomorrow|today|tmrw|tonight|day after tomorrow)\b",
            r"(?i)[,;]?\s*\bfor\s+\d+(?:\.\d+)?\s*(?:hrs?|hours?|hr|min|mins|minutes?)\b",
        ):
            stripped = re.sub(clause_pat, " ", stripped)
        stripped = re.sub(r"\s*[,;:]\s*$", "", stripped)
        stripped = re.sub(r"\s+-\s*$", "", stripped)
        stripped = re.sub(r"\s+", " ", stripped).strip(" ,.;:-")
        if stripped and stripped.lower() not in FILLER_ONLY_TASK_NAMES:
            task_name = stripped[:100]

    # 3. Priority, hours, category
    priority = _extract_priority(raw)
    hours = _extract_hours(raw)
    cat_m = re.search(r"\bcategory\s*[:=-]\s*([a-zA-Z &]+?)(?=\s*(?:,|;|$))", raw, re.IGNORECASE)
    category = _infer_category(cat_m.group(1) if cat_m else f"{task_name} {raw}")

    return {
        "name": task_name,
        "priority": priority,
        "daily_hours": round(hours, 2),
        "start_date": start_d,
        "deadline": end_d,
        "category": category,
    }


def _infer_category(text: str) -> str:
    low = text.lower()
    for cat, kws in CATEGORY_KEYWORDS.items():
        if any(kw in low for kw in kws):
            return cat
    return "Other"


def _find_matching_tasks(text: str, tasks: list[dict[str, Any]], *, llm_matched_task: str | None = None) -> list[dict[str, Any]]:
    active = [t for t in tasks if t["status"] not in ("completed", "skipped")]
    if not active:
        return []
    if llm_matched_task:
        lm = llm_matched_task.lower().strip()
        exact_llm = [t for t in active if t["name"].lower().strip() == lm]
        if exact_llm:
            return exact_llm
        sub_llm = [t for t in active if lm in t["name"].lower() or t["name"].lower() in lm]
        if sub_llm:
            return sub_llm
    low = text.lower()
    exact = [t for t in active if t["name"].lower() in low]
    if exact:
        return exact
    tokens = {tok for tok in re.findall(r"[a-zA-Z0-9]+", low) if len(tok) >= 2 and tok not in STOPWORDS_FOR_TASK_MATCH}
    scored: list[tuple[float, dict[str, Any]]] = []
    for t in active:
        t_words = set(re.findall(r"[a-zA-Z0-9]+", t["name"].lower()))
        overlap = len(tokens & t_words)
        fuzzy = max([SequenceMatcher(None, tok, tw).ratio() for tok in tokens for tw in t_words] or [0.0])
        score = overlap * 2.0 + (fuzzy if fuzzy >= 0.72 else 0.0)
        if score > 0:
            scored.append((score, t))
    scored.sort(key=lambda x: -x[0])
    return [t for _, t in scored]


def _extract_draft_task_name(text: str) -> str:
    cleaned = text
    for pat in (
        r"(?i)\b(i|we|me|my|can|could|would|should|will|want|wanna|lemme|need|like|have|got|to|kindly|please|pls|just|do|one|thing|remind|about|throw|jot|down|log)\b",
        r"(?i)\b(add|ad|at|create|new|schedule|plan|keep|put|set|make|a|an|the|task|tasks|for|on|by|tomorrow|today|tmrw|tonight|day after tomorrow|priority|high|low|medium|urgent|hour|hours|hr|hrs|min|mins|minutes|minute|daily|per day)\b",
    ):
        cleaned = re.sub(pat, " ", cleaned)
    cleaned = re.sub(r"\b\d+(?:\.\d+)?\b", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .,-:;!?")
    rem = [tok.lower() for tok in re.findall(r"[a-zA-Z0-9]+", cleaned)]
    if not rem or all(tok in FILLER_ONLY_TASK_NAMES for tok in rem):
        return ""
    return cleaned[:100] if len(cleaned) >= 2 else ""


def classify_intent_with_confidence(text: str) -> tuple[str, float]:
    low = re.sub(r"\s+", " ", text.lower().strip())
    if not low:
        return "HELP_FALLBACK", 0.0

    # Fast exact single/short greetings & gratitude
    clean_words = re.sub(r"[^a-z\s']", "", low).strip()
    if clean_words in {"hi", "hello", "hey", "yo", "sup", "hiya", "howdy", "morning", "hey tars", "hi tars", "hello tars"}:
        return "GREETING", 0.99
    if clean_words in {"thanks", "thank you", "ty", "thx", "cheers", "appreciate it", "thanks tars"}:
        return "GRATITUDE", 0.99
    if clean_words in {"bye", "goodbye", "gn", "later", "see ya", "good night", "bye tars"}:
        return "FAREWELL", 0.99
    if clean_words in {"nice", "cool", "sweet", "awesome", "got it", "okay", "ok", "ok cool", "sounds good", "great", "brilliant"}:
        return "SMALL_TALK", 0.90

    scores: dict[str, float] = {intent: 0.0 for intent in SUPPORTED_INTENTS}
    for intent, rules in INTENT_RULES.items():
        for phrase, weight in rules:
            p = phrase.strip()
            if re.search(rf"(?<![a-z0-9]){re.escape(p)}(?![a-z0-9])", low):
                bonus = min(0.06, len(p) / 300.0)
                scores[intent] = max(scores[intent], min(0.99, weight + bonus))

    # Disambiguate meal/routine casual statements ("i had pizza for dinner") vs real routine questions
    if scores["SHOW_DAILY_ROUTINE"] >= 0.85:
        is_routine_question = any(
            q in low
            for q in (
                "what", "when", "tell", "show", "check", "my ", "routine", "time", "timing",
                "schedule", "how long", "where", "list", "info", "details", "?",
            )
        )
        if not is_routine_question:
            scores["SHOW_DAILY_ROUTINE"] = 0.0

    # Explicit task field edits ("change mini project priority to high", "rename X to Y", "update deadline", "progress to 60%")
    task_edit_markers = (
        "priority", "deadline", "due date", "progress to", "update progress", "set progress",
        "change progress", "percent", "%", "rename", "category", "duration",
        "hours a day", "hours per day", "hr/day", "extend ",
    )
    if (
        "weekly progress" not in low
        and "week progress" not in low
        and any(k in low for k in task_edit_markers)
        and not any(k in low for k in ("add task", "new task", "create task"))
    ):
        scores["MODIFY_TASK"] = max(scores["MODIFY_TASK"], 0.995)

    # Smart disambiguation: "move/shift/put/slot <item> to <specific clock time>" -> MODIFY_TIMETABLE
    has_clock_time = bool(_extract_times(low))
    if scores["MODIFY_TASK"] < 0.90 and has_clock_time and any(k in low for k in ("move ", "shift ", "put ", "slot ", "schedule ", "set ", "change ", "add ", "block ", "update ")):
        if not any(k in low for k in ("delay ", "postpone ", "push back ", "bump ")):
            if any(k in low for k in ("sleep", "wake", "bedtime", "lunch", "launch", "dinner", "breakfast", "break", "college", "gym", "preferred", "block ", "to ")):
                scores["MODIFY_TIMETABLE"] = max(scores["MODIFY_TIMETABLE"], 0.995)

    # Action beats read-only lookup for timetable modifications ("remove evening break", "change sleep time to ...", "add breakfast ...")
    if any(k in low for k in ("change my sleep", "set my sleep", "set sleep", "change bedtime", "set my bedtime", "change my wake", "set my wake", "set wake", "add breakfast", "add lunch", "add dinner", "add gym", "add a break", "add evening break", "remove evening break", "remove dinner", "remove lunch", "remove launch", "delete launch", "remove duplicate", "delete duplicate", "approve the schedule", "approve proposal", "reject proposal", "cancel proposal")):
        scores["MODIFY_TIMETABLE"] = 0.995
        scores["DELETE_TASK"] = 0.0

    # Explicit reschedule verbs beat ADD_TASK
    if re.search(r"\b(reschedule|re-schedule|re schedule|reshedule|prepone)\b", low):
        scores["RESCHEDULE_TASK"] = max(scores["RESCHEDULE_TASK"], 0.995)

    # Disambiguate weekday schedule queries like "mini project time on Monday"
    if (
        scores["MODIFY_TIMETABLE"] < 0.85
        and scores["MODIFY_TASK"] < 0.85
        and scores["ADD_TASK"] < 0.70
        and scores["DELAY_TASK"] < 0.70
        and any(re.search(rf"\b{wd}\b", low) for _, names in _WEEKDAY_ALIASES for wd in names)
        and any(k in low for k in ("time", "timing", "schedule", "timetable", "task", "when", "plan", "session"))
    ):
        scores["SHOW_TODAY_SCHEDULE"] = max(scores["SHOW_TODAY_SCHEDULE"], 0.92)

    best_intent = max(scores, key=lambda k: scores[k])
    best_score = scores[best_intent]

    ml_intent, ml_conf = predict_intent_ml(low)
    has_greeting_word = any(
        re.search(rf"\b{gw}\b", low)
        for gw in ("hi", "hello", "hey", "morning", "afternoon", "evening", "yo", "sup", "hiya", "howdy")
    )
    if ml_intent == "GREETING" and not has_greeting_word:
        ml_intent, ml_conf = "HELP_FALLBACK", 0.0

    if best_score >= 0.85:
        return best_intent, round(min(0.99, max(best_score, ml_conf + 0.15) if ml_intent == best_intent else best_score), 3)
    if best_score >= 0.72:
        if ml_intent == best_intent:
            return best_intent, round(min(0.98, best_score + 0.08), 3)
        if ml_conf >= 0.68:
            return ml_intent, round(ml_conf, 3)
        return best_intent, round(best_score, 3)
    if ml_conf >= 0.62:
        return ml_intent, round(ml_conf, 3)
    return "HELP_FALLBACK", round(max(best_score, ml_conf * 0.5), 3)


def classify_intent(text: str) -> str:
    intent, _ = classify_intent_with_confidence(text)
    return intent


def detect_routine_topics(message: str) -> list[str]:
    low = message.lower().strip()
    if any(p in low for p in ("full routine", "daily routine", "complete routine", "fixed commitments", "my commitments", "all commitments")):
        return ["all_routine"]
    hits = [topic for topic, kws in _ROUTINE_TOPIC_RULES if any(kw in low for kw in kws)]
    if hits:
        return hits
    ml_topic, ml_conf = predict_routine_topic_ml(low)
    if ml_conf >= 0.35 and ml_topic != "all_routine":
        return [ml_topic]
    return ["all_routine"]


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
            st_loc, et_loc = st.astimezone(tz), et.astimezone(tz)
            st_hm, et_hm = st_loc.strftime("%H:%M"), et_loc.strftime("%H:%M")
            st_lbl = st_loc.strftime("%I:%M %p").lstrip("0")
            et_lbl = et_loc.strftime("%I:%M %p").lstrip("0")
        except ValueError:
            st_hm, et_hm = str(c.get("start_at", "")), str(c.get("end_at", ""))
            st_lbl, et_lbl = st_hm, et_hm
        title = str(c.get("title", "")).strip()
        rule = str(c.get("recurrence_rule") or "DAILY").upper()
        key = (title.lower(), st_hm, et_hm, rule)
        if key in seen:
            continue
        seen.add(key)
        out.append({"id": c.get("id"), "title": title, "start_hm": st_hm, "end_hm": et_hm, "start_label": st_lbl, "end_label": et_lbl, "recurrence_rule": rule})
    out.sort(key=lambda x: x["start_hm"])
    return out


def _find_commitment(commitments: list[dict[str, Any]], keywords: tuple[str, ...]) -> dict[str, Any] | None:
    for c in commitments:
        if any(kw in c["title"].lower() for kw in keywords):
            return c
    return None


def _build_targeted_routine_reply(message: str, name: str, profile: dict[str, Any], comms: list[dict[str, Any]]) -> tuple[str, list[str]]:
    topics = detect_routine_topics(message)
    if topics == ["all_routine"]:
        comm_txt = ", ".join(f"{c['title']} ({c['start_label']}–{c['end_label']})" for c in comms) or "none set yet"
        hobbies = ", ".join(profile.get("hobbies") or []) or "none yet"
        goals = ", ".join(profile.get("goals") or []) or "none yet"
        return (
            f"Here's your routine, {name}: wake at {_format_12h(profile.get('wake_time'))}, sleep at {_format_12h(profile.get('sleep_time'))}, "
            f"preferred study hours {_format_12h(profile.get('preferred_start'))} to {_format_12h(profile.get('preferred_end'))} "
            f"({profile.get('min_session_minutes')}–{profile.get('max_session_minutes')} min sessions, {profile.get('break_minutes')} min breaks). "
            f"Daily commitments: {comm_txt}. Hobbies: {hobbies}. Goals: {goals}.",
            topics,
        )
    parts: list[str] = []
    for topic in topics:
        if topic == "sleep":
            parts.append(f"Your bedtime is set to {_format_12h(profile.get('sleep_time'))}.")
        elif topic == "wake":
            parts.append(f"You wake up at {_format_12h(profile.get('wake_time'))}.")
        elif topic == "breakfast":
            c = _find_commitment(comms, ("breakfast", "tiffin", "brunch"))
            parts.append(f"Breakfast is scheduled from {c['start_label']} to {c['end_label']} ({c['recurrence_rule']})." if c else "You don't have a breakfast time set yet. Just say \"add breakfast from 7:30 AM to 8 AM\" and I'll pop it in!")
        elif topic == "lunch":
            c = _find_commitment(comms, ("lunch", "launch"))
            if c:
                note = " (saved as 'launch')" if c["title"].lower() == "launch" else ""
                parts.append(f"Your lunch{note} is from {c['start_label']} to {c['end_label']} daily.")
            else:
                parts.append("No lunch time set yet. Say \"add lunch from 12:30 PM to 1 PM\" and I'll handle it!")
        elif topic == "dinner":
            c = _find_commitment(comms, ("dinner", "supper"))
            parts.append(f"Dinner is from {c['start_label']} to {c['end_label']} daily." if c else "No dinner time set yet. Want me to add one?")
        elif topic == "break":
            c = _find_commitment(comms, ("break", "tea", "rest"))
            bmin = profile.get("break_minutes")
            parts.append(f"Your {c['title']} runs from {c['start_label']} to {c['end_label']} daily, and breaks between study sessions are {bmin} min." if c else f"Breaks between study sessions are set to {bmin} minutes.")
        elif topic == "college":
            c = _find_commitment(comms, ("college", "class", "school", "office"))
            parts.append(f"Your {c['title']} is from {c['start_label']} to {c['end_label']} ({c['recurrence_rule']})." if c else "You don't have a college or office commitment added yet.")
        elif topic == "work_hours":
            parts.append(f"Your preferred study/work window is {_format_12h(profile.get('preferred_start'))} to {_format_12h(profile.get('preferred_end'))}.")
        elif topic == "session_limits":
            parts.append(f"Sessions run {profile.get('min_session_minutes')} to {profile.get('max_session_minutes')} minutes, with {profile.get('break_minutes')}-minute breaks.")
        elif topic == "availability":
            parts.append(f"Your preferred hours are {_format_12h(profile.get('preferred_start'))} to {_format_12h(profile.get('preferred_end'))}, working around {len(comms)} fixed commitment(s).")
        elif topic == "hobbies":
            val = ", ".join(profile.get("hobbies") or []) or "none saved yet"
            parts.append(f"Your hobbies: {val}.")
        elif topic == "interests":
            val = ", ".join(profile.get("interests") or []) or "none saved yet"
            parts.append(f"Your interests: {val}.")
        elif topic == "goals":
            val = ", ".join(profile.get("goals") or []) or "none saved yet"
            parts.append(f"Your goals: {val}.")
        elif topic == "profile":
            parts.append(f"You're {profile.get('full_name') or 'User'} ({profile.get('role') or 'role not set'}, {profile.get('timezone') or 'Asia/Kolkata'}).")
    return " ".join(parts), topics


def _friendly_social_reply(intent: str, message: str, name: str, hour_local: int, active_count: int, humor_level: int = 75) -> str:
    low = message.lower()
    if intent == "GREETING":
        salute = "Good morning" if hour_local < 12 else ("Good afternoon" if hour_local < 17 else "Good evening")
        extra = (
            f"You've got {active_count} active task{'s' if active_count != 1 else ''} lined up. What are we tackling first?"
            if active_count
            else "Your plate is clean right now — want to add a task or check your routine?"
        )
        return f"{salute}, {name}! I'm TARS. {extra}"
    if intent == "GRATITUDE":
        options = [
            f"Anytime, {name}! Always glad to have your back.",
            f"You got it, {name}! Keep crushing it — just holler if you need a tweak to the timetable.",
            f"My pleasure, {name}! Teamwork makes the schedule work.",
        ]
        return random.choice(options)
    if intent == "FAREWELL":
        if "night" in low:
            return f"Good night, {name}! Get solid rest — I'll keep your schedule ready for tomorrow."
        return f"Catch you later, {name}! Go make some progress and ping me whenever you're back."
    # SMALL_TALK
    if "humor" in low or "humour" in low:
        return f"Humor setting is at {humor_level}%, {name} — just enough to keep deadlines from feeling dramatic."
    if "joke" in low:
        return "Why did the procrastinator love the calendar? Because tomorrow always looks super productive! Ready to knock one thing out today?"
    if "who are you" in low or "your name" in low or "robot" in low:
        return f"I'm TARS, your personal productivity co-pilot. I track your tasks, routine, and timetable — and I'm always down to tweak your schedule on the fly."
    if any(w in low for w in ("tired", "exhausted", "overwhelmed", "stressed", "lazy")):
        return f"Totally fair, {name} — we all hit that wall. Take a quick breather, and if you want, I can push your next task back or lighten today's timetable."
    if "motivate" in low or "motivation" in low:
        return f"You've got this, {name}! One focused 25-minute block beats staring at the whole list. Tell me which task you wanna start and I'll slot it in."
    if "sorry" in low or "my bad" in low:
        return f"No worries at all, {name}! What can I fix or look up for you?"
    return f"Got it, {name}! Just tell me what you need — tasks, routine, weekly stats, or timetable changes."


def _execute_confirmed_action(store: SQLiteStore, user_id: str, action: dict[str, Any], tz: Any) -> tuple[str, dict[str, Any] | None, str]:
    atype = action.get("type")
    if atype == "ADD_TASK":
        draft = action["draft"]
        req = TaskCreateRequest(
            name=draft["name"],
            description=draft.get("description", "Added via TARS"),
            category=draft.get("category", "Other"),
            daily_hours=float(draft.get("daily_hours", 1.0)),
            start_date=date.fromisoformat(draft["start_date"]),
            deadline=date.fromisoformat(draft["deadline"]),
            priority=int(draft.get("priority", 3)),
        )
        res = create_task_with_proposal(store, user_id, req, trigger_proposal=True)
        return (f"Done! Added '{res['task']['name']}' and generated a fresh schedule proposal below.", res["proposal"], "ADD_TASK")

    if atype == "MARK_COMPLETE":
        res = perform_task_action(store, user_id, action["task_id"], TaskActionRequest(action="complete"))
        return (f"Awesome work! Marked '{res['task']['name']}' as complete and refreshed your schedule proposal.", res["proposal"], "MARK_COMPLETE")

    if atype == "DELAY_TASK":
        mins = int(action.get("delay_minutes", 30))
        res = perform_task_action(store, user_id, action["task_id"], TaskActionRequest(action="delay", delay_minutes=mins, reason="Delayed via TARS"))
        return (f"No problem — delayed '{res['task']['name']}' by {mins} minutes and drafted an updated schedule.", res["proposal"], "DELAY_TASK")

    if atype == "UPDATE_ROUTINE_TIME":
        updates = action["updates"]
        store.update_profile(user_id, updates)
        nice = ", ".join(f"{k.replace('_', ' ')} to {v}" for k, v in updates.items())
        return (f"Updated your routine: {nice}. All set!", None, "MODIFY_TIMETABLE")

    if atype == "UPSERT_COMMITMENT":
        avail = store.get_availability(user_id)
        title = str(action.get("commitment_title") or action["title"]).strip()
        start_at = action["start_at"]
        end_at = action["end_at"]
        rule = action.get("recurrence_rule", "DAILY")
        aliases = {title.lower()}
        if title.lower() in ("lunch", "launch"):
            aliases = {"lunch", "launch"}
        kept = [c for c in avail.get("fixed_commitments", []) if c.get("title", "").strip().lower() not in aliases]
        kept.append({"title": title, "start_at": start_at, "end_at": end_at, "recurrence_rule": rule, "is_active": True})
        store.replace_availability(user_id, avail.get("windows", []), kept)
        return (f"Updated your timetable! '{title}' is now scheduled {action['label']} ({rule}).", None, "MODIFY_TIMETABLE")

    if atype == "REMOVE_COMMITMENT":
        avail = store.get_availability(user_id)
        comm_title = str(action.get("commitment_title") or action["title"]).strip()
        target_low = comm_title.lower()
        aliases = {"lunch", "launch"} if target_low in ("lunch", "launch") else {target_low}
        before = len(avail.get("fixed_commitments", []))
        kept = [c for c in avail.get("fixed_commitments", []) if c.get("title", "").strip().lower() not in aliases]
        store.replace_availability(user_id, avail.get("windows", []), kept)
        removed = before - len(kept)
        return (f"Removed {removed} '{comm_title}' commitment(s) from your timetable.", None, "MODIFY_TIMETABLE")

    if atype == "SLOT_TASK_SESSION":
        sess = store.create_manual_session(
            user_id,
            task_id=action["task_id"],
            start_at=action["start_at"],
            end_at=action["end_at"],
            planned_minutes=int(action["planned_minutes"]),
        )
        return (f"Locked in! Scheduled '{action['task_name']}' for {action['label']}.", None, "MODIFY_TIMETABLE")

    if atype == "APPROVE_PROPOSAL":
        res = approve_proposal_for_user(store, user_id, action["proposal_id"])
        return (f"Approved! Your new schedule (v{res.get('new_schedule_version')}) is now live on your timetable.", None, "MODIFY_TIMETABLE")

    if atype == "MODIFY_TASK":
        updates_raw = dict(action.get("updates") or {})
        if "start_date" in updates_raw and isinstance(updates_raw["start_date"], str):
            updates_raw["start_date"] = date.fromisoformat(updates_raw["start_date"])
        if "deadline" in updates_raw and isinstance(updates_raw["deadline"], str):
            updates_raw["deadline"] = date.fromisoformat(updates_raw["deadline"])
        req = TaskUpdateRequest(**updates_raw)
        res = update_task_with_proposal(store, user_id, action["task_id"], req)
        return (
            f"Updated '{res['task']['name']}'! {action.get('change_desc', 'Changes applied')} and refreshed your schedule proposal.",
            res["proposal"],
            "MODIFY_TASK",
        )

    if atype == "DELETE_TASK":
        res = delete_task_with_proposal(store, user_id, action["task_id"])
        return (
            f"Deleted task '{action.get('task_name', 'task')}' from your list and refreshed your schedule proposal.",
            res.get("proposal"),
            "DELETE_TASK",
        )

    if atype == "START_TASK":
        res = perform_task_action(store, user_id, action["task_id"], TaskActionRequest(action="start"))
        return (f"Started '{res['task']['name']}' — good luck!", res["proposal"], "MODIFY_TASK")

    if atype == "SKIP_TASK":
        res = perform_task_action(store, user_id, action["task_id"], TaskActionRequest(action="skip", reason="Skipped via TARS"))
        return (f"Skipped '{res['task']['name']}' and updated your schedule proposal.", res["proposal"], "MODIFY_TASK")

    if atype == "REJECT_PROPOSAL":
        reject_proposal_for_user(store, user_id, action["proposal_id"])
        return ("Got it — dismissed that schedule proposal. Nothing was changed.", None, "MODIFY_TIMETABLE")

    return ("Done!", None, "MODIFY_TIMETABLE")


def _plan_task_modification(
    message: str,
    tasks: list[dict[str, Any]],
    today_local: date,
    *,
    llm_matched_task: str | None = None,
) -> tuple[str, dict[str, Any] | None]:
    low = re.sub(r"\s+", " ", message.lower().strip())
    active = [t for t in tasks if t["status"] not in ("completed", "skipped")]
    if not active:
        return ("You don't have any active tasks to modify yet. Say \"add a task\" to create one!", None)

    matches = _find_matching_tasks(message, tasks, llm_matched_task=llm_matched_task)
    if not matches and len(active) == 1:
        matches = [active[0]]
    if not matches:
        names = ", ".join(f"'{t['name']}'" for t in active[:5])
        return (f"Which task would you like to modify? Your active tasks: {names}.", None)
    task = matches[0]

    # Status shortcuts: start / in progress / skip
    if re.search(r"\b(start|begin|mark .*in progress)\b", low):
        pending = {
            "type": "START_TASK",
            "title": f"Start '{task['name']}'",
            "summary": f"Mark '{task['name']}' as in progress",
            "task_id": task["id"],
        }
        return (f"Ready to mark '{task['name']}' as in progress. Confirm below or say \"yes\"!", pending)
    if re.search(r"\bskip\b", low):
        pending = {
            "type": "SKIP_TASK",
            "title": f"Skip '{task['name']}'",
            "summary": f"Mark '{task['name']}' as skipped",
            "task_id": task["id"],
        }
        return (f"Ready to skip '{task['name']}'. Confirm below or say \"yes\"!", pending)

    updates: dict[str, Any] = {}
    changes: list[str] = []

    # 1. Rename task ("rename mini project to major project")
    ren_m = re.search(r"(?:rename|change (?:the )?name of)\s+.+?\s+to\s+(.+)$", message.strip(), re.IGNORECASE)
    if ren_m:
        new_name = ren_m.group(1).strip(" .?!\"'")
        if len(new_name) >= 2:
            updates["name"] = new_name[:160]
            changes.append(f"name → '{updates['name']}'")

    # 2. Priority ("priority to high/urgent/low/medium/1..5", "make it urgent")
    prio_val: int | None = None
    pm_num = re.search(r"priority\s+(?:to|as|=)?\s*([1-5])\b|\bp([1-5])\b", low)
    if pm_num:
        prio_val = int(pm_num.group(1) or pm_num.group(2))
    elif "priority" in low or any(w in low for w in ("urgent", "critical", "make it high", "make it low", "make it medium")):
        if any(w in low for w in ("very high", "urgent", "critical", "highest", "asap", "top")):
            prio_val = 5
        elif "high" in low or "important" in low:
            prio_val = 4
        elif "medium" in low or "normal" in low or "moderate" in low:
            prio_val = 3
        elif "very low" in low or "lowest" in low:
            prio_val = 1
        elif "low" in low:
            prio_val = 2
    if prio_val is not None:
        updates["priority"] = prio_val
        changes.append(f"priority → P{prio_val}/5")

    # 3. Deadline / due date ("deadline to friday", "extend by 2 days")
    ext_m = re.search(r"extend\s+.*?by\s+(\d+)\s*(day|days|week|weeks)", low)
    if ext_m:
        qty = int(ext_m.group(1))
        days_add = qty * (7 if "week" in ext_m.group(2) else 1)
        new_dl = date.fromisoformat(task["deadline"]) + timedelta(days=days_add)
        updates["deadline"] = new_dl.isoformat()
        changes.append(f"deadline → {new_dl.isoformat()}")
    elif any(k in low for k in ("deadline", "due date", "due on", "due by")):
        target_dl, has_exp = _extract_target_date(message, today_local)
        if has_exp:
            updates["deadline"] = target_dl.isoformat()
            if target_dl < date.fromisoformat(task["start_date"]):
                updates["start_date"] = target_dl.isoformat()
            changes.append(f"deadline → {target_dl.isoformat()}")

    # 4. Daily hours / duration ("change mini project to 3 hours a day", "duration to 90 min")
    if re.search(r"(hour|hours|hr|hrs|min|mins|minute|minutes|duration)", low):
        hrs = _extract_hours(message)
        if 0.25 <= hrs <= 12.0:
            updates["daily_hours"] = round(hrs, 2)
            changes.append(f"daily hours → {round(hrs, 2)}h/day")

    # 5. Progress % ("progress to 60%", "finished half of ...")
    prog_m = re.search(r"(\d{1,3})\s*(?:%|percent)", low)
    if prog_m:
        pct = max(0, min(100, int(prog_m.group(1))))
        updates["progress_percent"] = pct
        changes.append(f"progress → {pct}%")
    elif "half" in low and ("progress" in low or "done" in low or "finished" in low):
        updates["progress_percent"] = 50
        changes.append("progress → 50%")

    # 6. Category ("category to Academics")
    if "category" in low:
        cat_match = None
        for cat in CATEGORY_KEYWORDS:
            if cat.lower() in low:
                cat_match = cat
                break
        if not cat_match:
            cat_match = _infer_category(low.split("category", 1)[1])
        if cat_match and cat_match != "Other":
            updates["category"] = cat_match
            changes.append(f"category → {cat_match}")

    if not updates:
        return (
            f"What would you like to change for '{task['name']}'? You can say:\n"
            f"• \"Rename {task['name']} to ...\"\n"
            f"• \"Set {task['name']} priority to high\"\n"
            f"• \"Change {task['name']} deadline to Friday\"\n"
            f"• \"Update {task['name']} progress to 60%\"\n"
            f"• \"Change {task['name']} to 2 hours a day\"",
            None,
        )

    change_desc = ", ".join(changes)
    pending = {
        "type": "MODIFY_TASK",
        "title": f"Update '{task['name']}'",
        "summary": f"Modify '{task['name']}': {change_desc}",
        "task_id": task["id"],
        "updates": updates,
        "change_desc": change_desc,
    }
    return (f"Ready to update '{task['name']}' ({change_desc}). Confirm below or say \"yes\"!", pending)


def _plan_timetable_modification(
    message: str,
    store: SQLiteStore,
    user_id: str,
    tasks: list[dict[str, Any]],
    today_local: date,
    tz: Any,
    comms: list[dict[str, Any]],
) -> tuple[str, dict[str, Any] | None]:
    low = message.lower().strip()
    times = _extract_times(low)

    # 1. Approve / Reject pending proposal
    if "approve" in low and any(k in low for k in ("schedule", "proposal", "timetable")):
        prop = store.get_latest_pending_proposal(user_id)
        if not prop:
            return ("There's no pending schedule proposal right now. Say \"update my schedule\" if you'd like me to build one!", None)
        res = approve_proposal_for_user(store, user_id, prop["id"])
        return (f"Approved! Your new timetable (v{res.get('new_schedule_version')}) is now live.", None)

    if any(k in low for k in ("reject", "dismiss", "cancel")) and "proposal" in low:
        prop = store.get_latest_pending_proposal(user_id)
        if not prop:
            return ("There's no pending proposal to dismiss right now.", None)
        reject_proposal_for_user(store, user_id, prop["id"])
        return ("Proposal dismissed — your current timetable stays untouched.", None)

    # 2. Update routine timings (wake, sleep, break duration, preferred hours)
    if "sleep" in low or "bedtime" in low:
        if times:
            hhmm = times[0].strftime("%H:%M")
            lbl = _format_12h(hhmm)
            pending = {"type": "UPDATE_ROUTINE_TIME", "title": "Update Sleep Time", "summary": f"Set sleep / bedtime to {lbl} ({hhmm})", "updates": {"sleep_time": hhmm}}
            return (f"Ready to set your bedtime to {lbl}. Confirm below or just say \"yes\"!", pending)
    if "wake" in low:
        if times:
            hhmm = times[0].strftime("%H:%M")
            lbl = _format_12h(hhmm)
            pending = {"type": "UPDATE_ROUTINE_TIME", "title": "Update Wake Time", "summary": f"Set wake-up time to {lbl} ({hhmm})", "updates": {"wake_time": hhmm}}
            return (f"Ready to set your wake-up time to {lbl}. Confirm below or say \"yes\"!", pending)
    if "break" in low and ("duration" in low or "minute" in low or "min" in low) and "remove" not in low and "evening break" not in low:
        m = re.search(r"(\d+)\s*(?:min|mins|minute|minutes)", low)
        if m:
            bmin = max(0, min(60, int(m.group(1))))
            pending = {"type": "UPDATE_ROUTINE_TIME", "title": "Update Break Duration", "summary": f"Set study break length to {bmin} minutes", "updates": {"break_minutes": bmin}}
            return (f"Ready to change your break duration to {bmin} minutes. Confirm below or say \"yes\"!", pending)
    if "preferred" in low and len(times) >= 2:
        st_hm, en_hm = times[0].strftime("%H:%M"), times[1].strftime("%H:%M")
        pending = {"type": "UPDATE_ROUTINE_TIME", "title": "Update Preferred Hours", "summary": f"Set preferred hours to {_format_12h(st_hm)} – {_format_12h(en_hm)}", "updates": {"preferred_start": st_hm, "preferred_end": en_hm}}
        return (f"Ready to set your preferred study window to {_format_12h(st_hm)}–{_format_12h(en_hm)}. Confirm below or say \"yes\"!", pending)

    # 3. Remove a fixed commitment
    if any(w in low for w in ("remove", "delete", "drop", "cancel")):
        for kw, canonical in (
            ("evening break", "evening break"), ("launch", "launch"), ("lunch", "lunch"),
            ("dinner", "dinner"), ("breakfast", "breakfast"), ("college", "college"),
            ("gym", "gym"), ("break", "evening break"),
        ):
            if kw in low:
                existing = _find_commitment(comms, (kw,) if kw != "lunch" else ("lunch", "launch"))
                if existing:
                    pending = {"type": "REMOVE_COMMITMENT", "title": f"Remove '{existing['title']}'", "commitment_title": existing["title"], "summary": f"Remove '{existing['title']}' ({existing['start_label']}–{existing['end_label']}) from your timetable"}
                    return (f"Ready to remove '{existing['title']}' from your timetable. Confirm below or say \"yes\"!", pending)
        return ("Which commitment would you like me to remove? (For example: \"remove evening break\" or \"remove launch\".)", None)

    # 4. Add/update a named fixed commitment (breakfast, lunch, dinner, evening break, gym)
    for kw, title, default_mins in (
        ("breakfast", "breakfast", 30), ("lunch", "lunch", 30), ("launch", "lunch", 30),
        ("dinner", "dinner", 60), ("evening break", "evening break", 60), ("break", "break", 30),
        ("gym", "gym", 60), ("workout", "workout", 60),
    ):
        if kw in low and times:
            st_t = times[0]
            if len(times) >= 2:
                en_t = times[1]
            else:
                en_dt = datetime.combine(today_local, st_t) + timedelta(minutes=default_mins)
                en_t = en_dt.time()
            st_loc = datetime.combine(today_local, st_t, tzinfo=tz)
            en_loc = datetime.combine(today_local, en_t, tzinfo=tz)
            if en_loc <= st_loc:
                return ("End time needs to be after start time. Try something like \"add breakfast from 7:30 AM to 8 AM\".", None)
            lbl = f"{st_loc.strftime('%I:%M %p').lstrip('0')} to {en_loc.strftime('%I:%M %p').lstrip('0')}"
            pending = {
                "type": "UPSERT_COMMITMENT",
                "title": f"Update '{title}'",
                "commitment_title": title,
                "summary": f"Schedule '{title}' daily from {lbl}",
                "start_at": st_loc.astimezone(timezone.utc).isoformat(),
                "end_at": en_loc.astimezone(timezone.utc).isoformat(),
                "recurrence_rule": "DAILY",
                "label": lbl,
            }
            return (f"Ready to set '{title}' daily from {lbl}. Confirm below or just say \"yes\"!", pending)

    # 5. Slot / move a task session to an exact time on a day
    matches = _find_matching_tasks(message, tasks)
    if matches and times:
        task = matches[0]
        req_date, has_explicit = _extract_target_date(message, today_local)
        slot_date = req_date if has_explicit else today_local
        st_t = times[0]
        if len(times) >= 2:
            st_loc = datetime.combine(slot_date, st_t, tzinfo=tz)
            en_loc = datetime.combine(slot_date, times[1], tzinfo=tz)
        else:
            hrs = _extract_hours(message) if re.search(r"(hour|hr|min)", low) else max(0.5, min(2.0, float(task.get("daily_hours", 1.0))))
            st_loc = datetime.combine(slot_date, st_t, tzinfo=tz)
            en_loc = st_loc + timedelta(minutes=int(round(hrs * 60)))
        mins = max(15, int((en_loc - st_loc).total_seconds() // 60))
        lbl = f"{slot_date.strftime('%A, %b %d')} from {st_loc.strftime('%I:%M %p').lstrip('0')} to {en_loc.strftime('%I:%M %p').lstrip('0')}"
        # Check gentle overlap warning with fixed commitments
        overlap = None
        for c in comms:
            ch_st, cm_st = map(int, c["start_hm"].split(":"))
            ch_en, cm_en = map(int, c["end_hm"].split(":"))
            cs = datetime.combine(slot_date, time(ch_st, cm_st), tzinfo=tz)
            ce = datetime.combine(slot_date, time(ch_en, cm_en), tzinfo=tz)
            if st_loc < ce and en_loc > cs:
                overlap = f"{c['title']} ({c['start_label']}–{c['end_label']})"
                break
        warn = f" Heads up: this overlaps with {overlap}." if overlap else ""
        pending = {
            "type": "SLOT_TASK_SESSION",
            "title": f"Schedule '{task['name']}'",
            "summary": f"Add '{task['name']}' on {lbl} ({mins} min){warn}",
            "task_id": task["id"],
            "task_name": task["name"],
            "start_at": st_loc.astimezone(timezone.utc).isoformat(),
            "end_at": en_loc.astimezone(timezone.utc).isoformat(),
            "planned_minutes": mins,
            "label": lbl,
        }
        return (f"Ready to schedule '{task['name']}' on {lbl}.{warn} Confirm below or say \"yes\"!", pending)

    return (
        "I can update your timetable right here! Try things like:\n"
        "• \"Move mini project to 4 PM\"\n"
        "• \"Change my sleep time to 11:30 PM\"\n"
        "• \"Add breakfast from 7:30 AM to 8 AM\"\n"
        "• \"Remove evening break\"",
        None,
    )


def process_chat_message(
    store: SQLiteStore,
    user_id: str,
    *,
    message: str,
    preferred_language: str | None = "en",
    confirm_action: dict[str, Any] | None = None,
    style: str | None = None,
    humor_level: int | None = None,
    custom_instructions: str | None = None,
) -> dict[str, Any]:
    profile = store.get_profile(user_id)
    tz = safe_zoneinfo(profile.get("timezone"))
    now_local = datetime.now(timezone.utc).astimezone(tz)
    today_local = now_local.date()
    first_name = _extract_first_name(profile)
    session = store.get_or_create_chat_session(user_id)
    lang = "en"

    ollama_status = get_ollama_status()
    ollama_online = bool(ollama_status["available"])
    ollama_model = ollama_status.get("model")

    # Handle explicit button confirmation OR hands-free voice confirmation ("yes" / "confirm" / "go ahead")
    norm_msg = re.sub(r"[^a-z\s]", "", message.lower()).strip()
    if confirm_action is None and user_id in _PENDING_CONFIRM_CACHE:
        if norm_msg in _CONFIRM_WORDS:
            confirm_action = _PENDING_CONFIRM_CACHE.pop(user_id)
        elif norm_msg in _CANCEL_WORDS:
            _PENDING_CONFIRM_CACHE.pop(user_id, None)
            store.create_chat_message(user_id, {"session_id": session["id"], "role": "user", "content": message, "detected_language": lang, "intent": "CANCEL_ACTION"})
            reply = f"No problem, {first_name} — cancelled that change."
            amsg = store.create_chat_message(user_id, {"session_id": session["id"], "role": "assistant", "content": reply, "detected_language": lang, "intent": "CANCEL_ACTION"})
            return {"session_id": session["id"], "message": amsg, "detected_language": lang, "intent": "CANCEL_ACTION", "ollama_available": ollama_online, "ollama_model": ollama_model, "sources": [], "rag_indexed": 0, "proposal": None, "pending_confirmation": None, "assistant_name": "TARS"}

    if confirm_action:
        _PENDING_CONFIRM_CACHE.pop(user_id, None)
        store.create_chat_message(user_id, {"session_id": session["id"], "role": "user", "content": message, "detected_language": lang, "intent": f"CONFIRM_{confirm_action.get('type', 'ACTION')}"})
        reply, prop, c_intent = _execute_confirmed_action(store, user_id, confirm_action, tz)
        amsg = store.create_chat_message(user_id, {"session_id": session["id"], "role": "assistant", "content": reply, "detected_language": lang, "intent": c_intent})
        return {"session_id": session["id"], "message": amsg, "detected_language": lang, "intent": c_intent, "ollama_available": ollama_online, "ollama_model": ollama_model, "sources": [], "rag_indexed": 0, "proposal": prop, "pending_confirmation": None, "assistant_name": "TARS"}

    recent_history = store.list_chat_messages(user_id, session["id"], limit=6)
    last_assistant = next((m for m in reversed(recent_history) if m.get("role") == "assistant"), None)
    tasks = store.list_tasks(user_id)
    active_tasks = [t for t in tasks if t["status"] not in ("completed", "skipped")]
    active_task_names = [t["name"] for t in active_tasks]
    avail = store.get_availability(user_id)
    comms = _dedupe_commitments(avail.get("fixed_commitments", []), tz)
    commitment_names = [c["title"] for c in comms]

    det_intent, det_conf = classify_intent_with_confidence(message)
    if (
        det_intent == "HELP_FALLBACK"
        and last_assistant
        and last_assistant.get("intent") == "ADD_TASK"
        and "?" in (last_assistant.get("content") or "")
        and len(message.strip().split()) <= 8
    ):
        det_intent, det_conf = "ADD_TASK", 0.85

    llm_nlu: dict[str, Any] | None = None
    if ollama_online and (det_conf < 0.85 or det_intent in ("ADD_TASK", "MARK_COMPLETE", "DELAY_TASK", "HELP_FALLBACK")):
        llm_nlu = extract_nlu_with_llm(
            user_message=message,
            existing_task_names=active_task_names,
            commitment_names=commitment_names,
            preferred_language="en",
            today_iso=today_local.isoformat(),
            recent_history=recent_history,
        )

    intent = det_intent
    if llm_nlu:
        llm_intent = llm_nlu["intent"]
        llm_conf = float(llm_nlu.get("confidence") or 0.8)
        if det_intent == "HELP_FALLBACK" and llm_intent != "HELP_FALLBACK":
            intent = llm_intent
        elif det_conf < 0.80 and llm_conf >= 0.72:
            intent = llm_intent

    store.create_chat_message(user_id, {"session_id": session["id"], "role": "user", "content": message, "detected_language": lang, "intent": intent})

    proposal: dict[str, Any] | None = None
    pending_confirmation: dict[str, Any] | None = None
    grounded_facts = ""
    fallback_reply = ""
    rag_sources: list[dict[str, Any]] = []
    rag_indexed = 0
    use_llm_for_reply = False

    if intent in ("GREETING", "GRATITUDE", "FAREWELL"):
        fallback_reply = _friendly_social_reply(intent, message, first_name, now_local.hour, len(active_tasks), humor_level=75 if humor_level is None else humor_level)

    elif intent == "SMALL_TALK":
        low_sm = message.lower()
        if any(k in low_sm for k in ("humor", "humour", "joke", "who are you", "your name", "robot", "tired", "exhausted", "overwhelmed", "stressed", "lazy", "motivate", "motivation", "sorry", "my bad")):
            fallback_reply = _friendly_social_reply(intent, message, first_name, now_local.hour, len(active_tasks), humor_level=75 if humor_level is None else humor_level)
        else:
            rag_res = retrieve_user_context(store, user_id, query=message, today_local=today_local, target_date=today_local, top_k=4)
            rag_sources, rag_indexed = rag_res["sources"], rag_res["total_indexed"]
            grounded_facts = rag_res["context_text"]
            fallback_reply = _friendly_social_reply(intent, message, first_name, now_local.hour, len(active_tasks), humor_level=75 if humor_level is None else humor_level)
            use_llm_for_reply = True

    elif intent == "SHOW_WEEKLY_PROGRESS":
        weekly = get_weekly_report(store, user_id, today_local)
        kpis = weekly["kpis"]
        rag_res = retrieve_user_context(store, user_id, query=message, today_local=today_local, target_date=today_local, top_k=5)
        rag_sources, rag_indexed = rag_res["sources"], rag_res["total_indexed"]
        grounded_facts = (
            f"Week: {weekly['date_range_label']}; Completed: {kpis['tasks_completed']['count']} ({kpis['tasks_completed']['percent']}%); "
            f"Pending: {kpis['tasks_pending']['count']}; Delayed: {kpis['tasks_delayed']['count']}; "
            f"Goal progress: {kpis['goal_progress']['percent']}%.\n{rag_res['context_text']}"
        )
        fallback_reply = (
            f"Here's your week ({weekly['date_range_label']}), {first_name}: "
            f"{kpis['tasks_completed']['count']} completed ({kpis['tasks_completed']['percent']}%), "
            f"{kpis['tasks_pending']['count']} pending, {kpis['tasks_delayed']['count']} delayed, "
            f"and goal progress is at {kpis['goal_progress']['percent']}%."
        )
        use_llm_for_reply = True

    elif intent == "SHOW_DAILY_ROUTINE":
        req_date, has_explicit = _extract_target_date(message, today_local)
        target_date = req_date if has_explicit else today_local
        rag_res = retrieve_user_context(store, user_id, query=message, today_local=today_local, target_date=target_date, top_k=5)
        rag_sources, rag_indexed = rag_res["sources"], rag_res["total_indexed"]
        fallback_reply, _topics = _build_targeted_routine_reply(message, first_name, profile, comms)

    elif intent == "SHOW_TODAY_SCHEDULE":
        low_q = message.lower()
        # Free-hand multi-day / week / range schedule queries (removes 1-day limit!)
        wants_multi_day = any(
            k in low_q
            for k in ("this week", "next week", "full week", "all days", "all upcoming", "next 7", "next 5", "next 14", "next 3", "upcoming week", "schedule for the week", "my timetable")
        )
        req_date, has_explicit = _extract_target_date(message, today_local)
        target_date = req_date if has_explicit else today_local
        if not has_explicit and not wants_multi_day and llm_nlu:
            ld = _parse_llm_target_date(llm_nlu.get("target_date"), today_local)
            if ld is not None:
                target_date = ld
        rag_res = retrieve_user_context(store, user_id, query=message, today_local=today_local, target_date=target_date, top_k=8)
        rag_sources, rag_indexed = rag_res["sources"], rag_res["total_indexed"]

        if wants_multi_day:
            nd_m = re.search(r"next\s+(\d{1,2})\s*day", low_q)
            horizon = min(14, max(2, int(nd_m.group(1)))) if nd_m else 7
            if "next week" in low_q:
                start_q = today_local + timedelta(days=7 - today_local.weekday())
            else:
                start_q = today_local
            wk = get_weekly_schedule(store, user_id, start_q)
            lines: list[str] = []
            for day_obj in wk.get("days", [])[:horizon]:
                d_lbl = date.fromisoformat(day_obj["date"]).strftime("%a %b %d")
                ss = day_obj.get("sessions", [])
                if ss:
                    s_txt = ", ".join(f"{s['task_name']} ({_format_dt_12h(s['local_start'])}–{_format_dt_12h(s['local_end'])})" for s in ss[:4])
                    lines.append(f"{d_lbl}: {s_txt}")
            if lines:
                fallback_reply = f"Here's your upcoming schedule ({len(lines)} active day(s)):\n" + "\n".join(f"• {ln}" for ln in lines)
            else:
                names = ", ".join(f"{t['name']} ({t['start_date']} → {t['deadline']}, P{t['priority']})" for t in active_tasks[:5]) or "none"
                fallback_reply = f"No approved sessions scheduled yet for the upcoming {horizon} days, {first_name}. Active tasks: {names}. Want me to generate a full multi-day timetable?"
            grounded_facts = f"Today: {today_local.strftime('%A, %Y-%m-%d')}\nMulti-day query ({horizon} days starting {start_q.isoformat()})\n{rag_res['context_text']}"
            use_llm_for_reply = True
        else:
            daily_sched = get_daily_schedule(store, user_id, target_date)
            sessions_day = daily_sched["sessions"]
            day_lbl = target_date.strftime("%A, %b %d")
            if sessions_day:
                s_str = ", ".join(f"{s['task_name']} ({_format_dt_12h(s['local_start'])}–{_format_dt_12h(s['local_end'])})" for s in sessions_day[:5])
                fallback_reply = f"For {day_lbl}, you have {len(sessions_day)} approved session(s): {s_str}."
            else:
                names = ", ".join(f"{t['name']} (due {t['deadline']}, P{t['priority']})" for t in active_tasks[:5]) or "none"
                fallback_reply = f"No approved study sessions on {day_lbl} yet, {first_name}. Active tasks on your radar: {names}. Want me to build a timetable?"
            grounded_facts = f"Today: {today_local.strftime('%A, %Y-%m-%d')}\nRequested date: {target_date.strftime('%A, %Y-%m-%d')}\n{rag_res['context_text']}"

    elif intent == "PRODUCTIVITY_SUMMARY":
        daily = get_daily_report(store, user_id, today_local)
        weekly = get_weekly_report(store, user_id, today_local)
        insights = " ".join(weekly.get("key_insights") or [])
        rag_res = retrieve_user_context(store, user_id, query=message, today_local=today_local, target_date=today_local, top_k=5)
        rag_sources, rag_indexed = rag_res["sources"], rag_res["total_indexed"]
        grounded_facts = (
            f"Today: {daily['tasks_completed']}/{daily['tasks_total']} completed, "
            f"{daily['completed_minutes']} min logged, adherence {daily['schedule_adherence']}%. "
            f"Insights: {insights}\n{rag_res['context_text']}"
        )
        fallback_reply = (
            f"Today you've completed {daily['tasks_completed']} of {daily['tasks_total']} active tasks "
            f"({daily['completed_minutes']} min logged, {daily['schedule_adherence']}% adherence). {insights}".strip()
        )
        use_llm_for_reply = True

    elif intent == "MODIFY_TASK":
        fallback_reply, pending_confirmation = _plan_task_modification(
            message,
            tasks,
            today_local,
            llm_matched_task=(llm_nlu.get("matched_task") if llm_nlu else None),
        )

    elif intent == "DELETE_TASK":
        matches = _find_matching_tasks(message, tasks, llm_matched_task=(llm_nlu.get("matched_task") if llm_nlu else None))
        if len(matches) >= 1:
            t = matches[0]
            pending_confirmation = {
                "type": "DELETE_TASK",
                "title": f"Delete '{t['name']}'",
                "summary": f"Permanently delete task '{t['name']}' from your list",
                "task_id": t["id"],
                "task_name": t["name"],
            }
            fallback_reply = f"Ready to delete '{t['name']}'. Confirm below or say \"yes\" to remove it."
        else:
            names = ", ".join(f"'{t['name']}'" for t in active_tasks[:5]) or "none"
            fallback_reply = f"Which task would you like to delete? Your active tasks: {names}."

    elif intent == "MODIFY_TIMETABLE":
        fallback_reply, pending_confirmation = _plan_timetable_modification(message, store, user_id, tasks, today_local, tz, comms)

    elif intent in ("UPDATE_SCHEDULE", "RESCHEDULE_TASK"):
        if not active_tasks:
            fallback_reply = f"You don't have any active tasks yet, {first_name}. Add a task first and I'll build your timetable right away!"
        else:
            llm_match = llm_nlu.get("matched_task") if llm_nlu else None
            matches = _find_matching_tasks(message, tasks, llm_matched_task=llm_match) if intent == "RESCHEDULE_TASK" else []
            trigger = f"TARS reschedule for '{matches[0]['name']}'" if len(matches) == 1 else "TARS adaptive schedule update"
            proposal = build_proposal_for_user(store, user_id, trigger_reason=trigger)
            fallback_reply = (
                f"Done! I put together a fresh timetable proposal with {len(proposal['proposed_sessions'])} sessions "
                f"({len(proposal['changes'])} change(s)). Review the card below and hit Approve — or just say \"approve the schedule\"!"
            )

    elif intent == "ADD_TASK":
        parsed = _extract_add_task_fields(message, today_local)
        task_name = parsed["name"]
        if not task_name and llm_nlu and llm_nlu.get("task_name"):
            task_name = str(llm_nlu["task_name"]).strip()[:100]
        hours = parsed["daily_hours"]
        # Honor explicit LLM hours ONLY when user didn't specify hours/duration in text
        if not re.search(r"(?:hours?|hrs?|duration|min|mins|minutes?|\d{1,2}:\d{2})", message.lower()) and llm_nlu and llm_nlu.get("daily_hours"):
            lh = float(llm_nlu["daily_hours"])
            if 0.25 <= lh <= 16.0:
                hours = round(lh, 2)
        start_d = parsed["start_date"]
        target_date = parsed["deadline"]
        priority = parsed["priority"]
        # Honor explicit LLM priority ONLY if user didn't write a priority keyword/number
        if not re.search(r"\b(?:priority|urgent|critical|important|low|medium|high|p[1-5])\b", message.lower()) and llm_nlu and llm_nlu.get("priority"):
            lp = int(llm_nlu["priority"])
            if 1 <= lp <= 5:
                priority = lp
        category = parsed["category"]
        if category == "Other" and llm_nlu and llm_nlu.get("category"):
            category = llm_nlu["category"]
        prio_label = {1: "Very Low", 2: "Low", 3: "Medium", 4: "High", 5: "Very High"}.get(priority, "Medium")
        hhmm = _format_hours_hhmm(hours)
        if not task_name:
            fallback_reply = "Sure thing! What should I call the task, daily time (HH:MM), priority, and start/end dates?"
        else:
            draft = {
                "name": task_name,
                "description": f"Added via TARS: {message}",
                "category": category,
                "daily_hours": hours,
                "start_date": start_d.isoformat(),
                "deadline": target_date.isoformat(),
                "priority": priority,
            }
            pending_confirmation = {
                "type": "ADD_TASK",
                "title": "Confirm New Task",
                "summary": f"Add '{task_name}' ({category}, {hhmm}/day, {prio_label} priority (P{priority}), {start_d.isoformat()} → {target_date.isoformat()})",
                "draft": draft,
            }
            fallback_reply = (
                f"Got it — ready to add '{task_name}' ({category}, {hhmm}/day, "
                f"{prio_label} priority (P{priority}), {start_d.isoformat()} to {target_date.isoformat()}). "
                "Confirm below or just say \"yes\"!"
            )

    elif intent == "MARK_COMPLETE":
        matches = _find_matching_tasks(message, tasks, llm_matched_task=(llm_nlu.get("matched_task") if llm_nlu else None))
        if len(matches) == 1:
            t = matches[0]
            pending_confirmation = {"type": "MARK_COMPLETE", "title": "Confirm Completion", "summary": f"Mark '{t['name']}' as completed", "task_id": t["id"]}
            fallback_reply = f"Nice work! Confirm below (or say \"yes\") to mark '{t['name']}' complete and refresh your schedule."
        elif len(matches) > 1:
            names = ", ".join(f"'{m['name']}'" for m in matches[:4])
            fallback_reply = f"I found a few matches: {names}. Which one did you knock out?"
        else:
            fallback_reply = "Which task did you finish? Just drop the task name and I'll check it off."

    elif intent == "DELAY_TASK":
        mins = max(5, min(720, int(llm_nlu["delay_minutes"]))) if llm_nlu and llm_nlu.get("delay_minutes") else _extract_minutes_from_delay(message)
        matches = _find_matching_tasks(message, tasks, llm_matched_task=(llm_nlu.get("matched_task") if llm_nlu else None))
        if len(matches) == 1:
            t = matches[0]
            pending_confirmation = {"type": "DELAY_TASK", "title": "Confirm Delay", "summary": f"Delay '{t['name']}' by {mins} minutes", "task_id": t["id"], "delay_minutes": mins}
            fallback_reply = f"Sure — ready to bump '{t['name']}' back by {mins} minutes. Confirm below or say \"yes\"!"
        elif len(matches) > 1:
            names = ", ".join(f"'{m['name']}'" for m in matches[:4])
            fallback_reply = f"Which task should I delay by {mins} minutes? Matches: {names}."
        else:
            fallback_reply = "Tell me which task to delay — for example, \"bump mini project back 30 minutes\"."

    else:
        rag_res = retrieve_user_context(store, user_id, query=message, today_local=today_local, target_date=today_local, top_k=6)
        rag_sources, rag_indexed = rag_res["sources"], rag_res["total_indexed"]
        grounded_facts = rag_res["context_text"]
        fallback_reply = (
            f"I heard you say \"{message.strip()}\", {first_name}, and I'm not completely sure which action you meant yet. "
            "You can ask me anything directly, or say things like \"set mini project priority to high\", "
            "\"show my weekly progress\", \"move mini project to 4 PM\", or \"what's my routine?\""
        )
        use_llm_for_reply = True

    if pending_confirmation is not None:
        _PENDING_CONFIRM_CACHE[user_id] = pending_confirmation

    final_reply = fallback_reply
    if use_llm_for_reply and ollama_online and grounded_facts:
        llm_reply = generate_grounded_reply(
            user_message=message,
            language="en",
            intent=intent,
            grounded_facts=grounded_facts,
            recent_history=recent_history,
            style=style,
            humor_level=humor_level,
            custom_instructions=custom_instructions,
        )
        if llm_reply:
            final_reply = llm_reply

    assistant_msg = store.create_chat_message(
        user_id,
        {"session_id": session["id"], "role": "assistant", "content": final_reply, "detected_language": lang, "intent": intent},
    )
    return {
        "session_id": session["id"],
        "message": assistant_msg,
        "detected_language": lang,
        "intent": intent,
        "ollama_available": ollama_online,
        "ollama_model": ollama_model,
        "sources": rag_sources,
        "rag_indexed": rag_indexed,
        "proposal": proposal,
        "pending_confirmation": pending_confirmation,
        "assistant_name": "TARS",
    }
