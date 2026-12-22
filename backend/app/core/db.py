from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.core.logging_config import get_logger

logger = get_logger(__name__)

JSON_FIELDS = {
    "interests",
    "hobbies",
    "goals",
    "notification_settings",
    "old_value",
    "new_value",
    "proposal_json",
}
BOOL_FIELDS = {"is_available", "is_active", "voice_enabled", "learning_enabled"}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash_password(password: str, salt: str | None = None) -> str:
    salt_val = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_val.encode("utf-8"), 120_000).hex()
    return f"{salt_val}${digest}"


def _verify_password(password: str, stored_hash: str) -> bool:
    if "$" not in stored_hash:
        return False
    salt_val, expected = stored_hash.split("$", 1)
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_val.encode("utf-8"), 120_000).hex()
    return hmac.compare_digest(actual, expected)


def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    data = dict(row)
    for key in list(data.keys()):
        if key in JSON_FIELDS and isinstance(data[key], str):
            try:
                data[key] = json.loads(data[key])
            except json.JSONDecodeError:
                pass
        elif key in BOOL_FIELDS and data[key] is not None:
            data[key] = bool(data[key])
    return data


def _rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [_row_to_dict(r) for r in rows if r is not None]  # type: ignore[misc]


DEFAULT_NOTIFICATION_SETTINGS = {
    "enabled": True,
    "lead_minutes": 15,
    "snooze_minutes": 10,
    "sound": True,
    "vibration": True,
    "require_interaction": True,
    "quiet_start": "23:00",
    "quiet_end": "06:30",
    "urgent_during_quiet": True,
    "types": {
        "upcoming_task": True,
        "starting_now": True,
        "missed_session": True,
        "deadline_approaching": True,
        "overdue_task": True,
        "task_auto_completed": True,
    },
    "categories": {},
}


class SQLiteStore:
    """Thread-safe local SQLite persistence mirroring the Supabase PostgreSQL schema."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self._conn.execute("PRAGMA journal_mode = WAL;")
        self._conn.execute("PRAGMA synchronous = NORMAL;")
        self._conn.execute("PRAGMA busy_timeout = 5000;")
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS local_users (
                    id TEXT PRIMARY KEY,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS password_reset_otps (
                    email TEXT PRIMARY KEY,
                    otp_hash TEXT NOT NULL,
                    expires_at REAL NOT NULL,
                    resend_after REAL NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS profiles (
                    id TEXT PRIMARY KEY,
                    full_name TEXT NOT NULL DEFAULT '',
                    role TEXT NOT NULL DEFAULT 'student',
                    interests TEXT NOT NULL DEFAULT '[]',
                    hobbies TEXT NOT NULL DEFAULT '[]',
                    goals TEXT NOT NULL DEFAULT '[]',
                    timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
                    language TEXT NOT NULL DEFAULT 'en',
                    voice_enabled INTEGER NOT NULL DEFAULT 0,
                    theme TEXT NOT NULL DEFAULT 'light',
                    wake_time TEXT NOT NULL DEFAULT '06:30',
                    sleep_time TEXT NOT NULL DEFAULT '23:00',
                    preferred_start TEXT NOT NULL DEFAULT '08:00',
                    preferred_end TEXT NOT NULL DEFAULT '21:00',
                    min_session_minutes INTEGER NOT NULL DEFAULT 25,
                    max_session_minutes INTEGER NOT NULL DEFAULT 90,
                    break_minutes INTEGER NOT NULL DEFAULT 10,
                    learning_enabled INTEGER NOT NULL DEFAULT 1,
                    learning_reset_at TEXT NULL,
                    notification_settings TEXT NOT NULL DEFAULT '{}',
                    schedule_version INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS availability_windows (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                    weekday INTEGER NOT NULL,
                    start_time TEXT NOT NULL,
                    end_time TEXT NOT NULL,
                    is_available INTEGER NOT NULL DEFAULT 1,
                    label TEXT NOT NULL DEFAULT 'Available'
                );

                CREATE TABLE IF NOT EXISTS fixed_commitments (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                    title TEXT NOT NULL,
                    start_at TEXT NOT NULL,
                    end_at TEXT NOT NULL,
                    recurrence_rule TEXT NULL,
                    is_active INTEGER NOT NULL DEFAULT 1
                );

                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    category TEXT NOT NULL,
                    daily_hours REAL NOT NULL,
                    estimated_minutes INTEGER NOT NULL,
                    remaining_minutes INTEGER NOT NULL,
                    start_date TEXT NOT NULL,
                    deadline TEXT NOT NULL,
                    priority INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    progress_percent INTEGER NOT NULL DEFAULT 0,
                    timer_started_at TEXT NULL,
                    timer_elapsed_seconds INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    deleted_at TEXT NULL
                );

                CREATE TABLE IF NOT EXISTS task_events (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
                    event_type TEXT NOT NULL,
                    old_value TEXT NULL,
                    new_value TEXT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    occurred_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS schedule_sessions (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                    task_id TEXT NULL REFERENCES tasks(id) ON DELETE CASCADE,
                    start_at TEXT NOT NULL,
                    end_at TEXT NOT NULL,
                    planned_minutes INTEGER NOT NULL,
                    actual_minutes INTEGER NULL,
                    status TEXT NOT NULL DEFAULT 'planned',
                    source TEXT NOT NULL DEFAULT 'scheduler',
                    schedule_version INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS schedule_proposals (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                    based_on_version INTEGER NOT NULL,
                    proposal_json TEXT NOT NULL,
                    reason_summary TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    approved_at TEXT NULL
                );

                CREATE TABLE IF NOT EXISTS notifications (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                    task_id TEXT NULL REFERENCES tasks(id) ON DELETE CASCADE,
                    type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    body TEXT NOT NULL,
                    scheduled_for TEXT NOT NULL,
                    sent_at TEXT NULL,
                    read_at TEXT NULL,
                    dedupe_key TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued',
                    created_at TEXT NOT NULL,
                    UNIQUE(user_id, dedupe_key)
                );

                CREATE TABLE IF NOT EXISTS push_subscriptions (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                    endpoint TEXT NOT NULL,
                    p256dh TEXT NOT NULL,
                    auth_secret TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    last_success_at TEXT NULL,
                    revoked_at TEXT NULL,
                    UNIQUE(user_id, endpoint)
                );

                CREATE TABLE IF NOT EXISTS user_feedback (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                    task_id TEXT NULL REFERENCES tasks(id) ON DELETE SET NULL,
                    proposal_id TEXT NULL REFERENCES schedule_proposals(id) ON DELETE SET NULL,
                    rating INTEGER NOT NULL,
                    comment TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chat_sessions (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                    title TEXT NOT NULL DEFAULT 'Assistant Chat',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chat_messages (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                    session_id TEXT NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    detected_language TEXT NOT NULL DEFAULT 'en',
                    intent TEXT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS idempotency_keys (
                    user_id TEXT NOT NULL,
                    idem_key TEXT NOT NULL,
                    response_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (user_id, idem_key)
                );
                """
            )
            # Safe idempotent migration for existing SQLite databases
            task_cols = {r["name"] for r in self._conn.execute("PRAGMA table_info(tasks)").fetchall()}
            if "timer_started_at" not in task_cols:
                self._conn.execute("ALTER TABLE tasks ADD COLUMN timer_started_at TEXT NULL;")
            if "timer_elapsed_seconds" not in task_cols:
                self._conn.execute("ALTER TABLE tasks ADD COLUMN timer_elapsed_seconds INTEGER NOT NULL DEFAULT 0;")

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # --- Local Auth ---
    def create_local_user(self, email: str, password: str, full_name: str = "") -> dict[str, Any]:
        norm_email = email.strip().lower()
        now = utc_now_iso()
        user_id = str(uuid.uuid4())
        pw_hash = _hash_password(password)
        with self._lock, self._conn:
            existing = self._conn.execute("SELECT id FROM local_users WHERE email = ?", (norm_email,)).fetchone()
            if existing:
                raise ValueError("An account with this email already exists.")
            self._conn.execute(
                "INSERT INTO local_users (id, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
                (user_id, norm_email, pw_hash, now),
            )
            self._ensure_profile_locked(user_id, full_name=full_name or norm_email.split("@")[0])
        return {"id": user_id, "email": norm_email, "created_at": now}

    def authenticate_local_user(self, email: str, password: str) -> dict[str, Any] | None:
        norm_email = email.strip().lower()
        with self._lock:
            row = self._conn.execute(
                "SELECT id, email, password_hash FROM local_users WHERE email = ?", (norm_email,)
            ).fetchone()
            if not row or not _verify_password(password, row["password_hash"]):
                return None
            return {"id": row["id"], "email": row["email"]}

    def get_local_user_by_email(self, email: str) -> dict[str, Any] | None:
        norm_email = email.strip().lower()
        with self._lock:
            row = self._conn.execute(
                "SELECT id, email FROM local_users WHERE email = ?", (norm_email,)
            ).fetchone()
            return {"id": row["id"], "email": row["email"]} if row else None

    def save_password_otp(self, email: str, otp_hash: str, expires_at: float, resend_after: float) -> None:
        norm_email = email.strip().lower()
        now = utc_now_iso()
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO password_reset_otps (email, otp_hash, expires_at, resend_after, attempts, created_at)
                VALUES (?, ?, ?, ?, 0, ?)
                ON CONFLICT(email) DO UPDATE SET
                    otp_hash = excluded.otp_hash,
                    expires_at = excluded.expires_at,
                    resend_after = excluded.resend_after,
                    attempts = 0,
                    created_at = excluded.created_at
                """,
                (norm_email, otp_hash, expires_at, resend_after, now),
            )

    def get_password_otp(self, email: str) -> dict[str, Any] | None:
        norm_email = email.strip().lower()
        with self._lock:
            row = self._conn.execute(
                "SELECT email, otp_hash, expires_at, resend_after, attempts FROM password_reset_otps WHERE email = ?",
                (norm_email,),
            ).fetchone()
            return dict(row) if row else None

    def increment_otp_attempts(self, email: str) -> int:
        norm_email = email.strip().lower()
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE password_reset_otps SET attempts = attempts + 1 WHERE email = ?", (norm_email,)
            )
            row = self._conn.execute(
                "SELECT attempts FROM password_reset_otps WHERE email = ?", (norm_email,)
            ).fetchone()
            return int(row["attempts"]) if row else 0

    def delete_password_otp(self, email: str) -> None:
        norm_email = email.strip().lower()
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM password_reset_otps WHERE email = ?", (norm_email,))

    def reset_local_password(self, email: str, new_password: str) -> bool:
        norm_email = email.strip().lower()
        pw_hash = _hash_password(new_password)
        with self._lock, self._conn:
            cur = self._conn.execute(
                "UPDATE local_users SET password_hash = ? WHERE email = ?", (pw_hash, norm_email)
            )
            return cur.rowcount > 0

    def _ensure_profile_locked(self, user_id: str, full_name: str = "") -> dict[str, Any]:
        row = self._conn.execute("SELECT * FROM profiles WHERE id = ?", (user_id,)).fetchone()
        if row:
            return _row_to_dict(row)  # type: ignore[return-value]
        now = utc_now_iso()
        self._conn.execute(
            """
            INSERT INTO profiles (
                id, full_name, role, interests, hobbies, goals, timezone, language,
                voice_enabled, theme, wake_time, sleep_time, preferred_start, preferred_end,
                min_session_minutes, max_session_minutes, break_minutes, learning_enabled,
                notification_settings, schedule_version, created_at, updated_at
            ) VALUES (?, ?, 'student', '[]', '[]', '[]', 'Asia/Kolkata', 'en', 0, 'light',
                      '06:30', '23:00', '08:00', '21:00', 25, 90, 10, 1, ?, 1, ?, ?)
            """,
            (user_id, full_name, json.dumps(DEFAULT_NOTIFICATION_SETTINGS), now, now),
        )
        # Seed default Mon-Sun availability matching wake/preferred window so new users can schedule right away
        for weekday in range(7):
            self._conn.execute(
                """
                INSERT INTO availability_windows (id, user_id, weekday, start_time, end_time, is_available, label)
                VALUES (?, ?, ?, '07:00', '22:00', 1, 'Default Daily Window')
                """,
                (str(uuid.uuid4()), user_id, weekday),
            )
        row = self._conn.execute("SELECT * FROM profiles WHERE id = ?", (user_id,)).fetchone()
        return _row_to_dict(row)  # type: ignore[return-value]

    # --- Profile ---
    def get_profile(self, user_id: str) -> dict[str, Any]:
        with self._lock, self._conn:
            return self._ensure_profile_locked(user_id)

    def update_profile(self, user_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        with self._lock, self._conn:
            self._ensure_profile_locked(user_id)
            clean: dict[str, Any] = {}
            allowed = {
                "full_name",
                "role",
                "interests",
                "hobbies",
                "goals",
                "timezone",
                "language",
                "voice_enabled",
                "theme",
                "wake_time",
                "sleep_time",
                "preferred_start",
                "preferred_end",
                "min_session_minutes",
                "max_session_minutes",
                "break_minutes",
                "learning_enabled",
                "learning_reset_at",
                "notification_settings",
            }
            for k, v in updates.items():
                if k not in allowed or v is None:
                    continue
                if k in JSON_FIELDS:
                    clean[k] = json.dumps(v)
                elif k in BOOL_FIELDS:
                    clean[k] = 1 if v else 0
                else:
                    clean[k] = v
            clean["updated_at"] = utc_now_iso()
            assignments = ", ".join(f"{k} = ?" for k in clean.keys())
            self._conn.execute(f"UPDATE profiles SET {assignments} WHERE id = ?", [*clean.values(), user_id])
            row = self._conn.execute("SELECT * FROM profiles WHERE id = ?", (user_id,)).fetchone()
            return _row_to_dict(row)  # type: ignore[return-value]

    # --- Availability & Fixed Commitments ---
    def get_availability(self, user_id: str) -> dict[str, Any]:
        with self._lock, self._conn:
            self._ensure_profile_locked(user_id)
            windows = self._conn.execute(
                "SELECT * FROM availability_windows WHERE user_id = ? ORDER BY weekday, start_time", (user_id,)
            ).fetchall()
            commitments = self._conn.execute(
                "SELECT * FROM fixed_commitments WHERE user_id = ? ORDER BY start_at", (user_id,)
            ).fetchall()
            return {
                "windows": _rows_to_dicts(windows),
                "fixed_commitments": _rows_to_dicts(commitments),
            }

    def replace_availability(
        self, user_id: str, windows: list[dict[str, Any]], fixed_commitments: list[dict[str, Any]]
    ) -> dict[str, Any]:
        with self._lock, self._conn:
            self._ensure_profile_locked(user_id)
            self._conn.execute("DELETE FROM availability_windows WHERE user_id = ?", (user_id,))
            for w in windows:
                self._conn.execute(
                    """
                    INSERT INTO availability_windows (id, user_id, weekday, start_time, end_time, is_available, label)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        w.get("id") or str(uuid.uuid4()),
                        user_id,
                        int(w["weekday"]),
                        w["start_time"],
                        w["end_time"],
                        1 if w.get("is_available", True) else 0,
                        w.get("label", "Available"),
                    ),
                )
            self._conn.execute("DELETE FROM fixed_commitments WHERE user_id = ?", (user_id,))
            for c in fixed_commitments:
                self._conn.execute(
                    """
                    INSERT INTO fixed_commitments (id, user_id, title, start_at, end_at, recurrence_rule, is_active)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        c.get("id") or str(uuid.uuid4()),
                        user_id,
                        c["title"],
                        c["start_at"],
                        c["end_at"],
                        c.get("recurrence_rule"),
                        1 if c.get("is_active", True) else 0,
                    ),
                )
            return self.get_availability(user_id)

    # --- Tasks ---
    def list_tasks(
        self,
        user_id: str,
        status: str | None = None,
        category: str | None = None,
        from_date: str | None = None,
        to_date: str | None = None,
        include_deleted: bool = False,
    ) -> list[dict[str, Any]]:
        clauses = ["user_id = ?"]
        params: list[Any] = [user_id]
        if not include_deleted:
            clauses.append("deleted_at IS NULL")
        if status:
            clauses.append("status = ?")
            params.append(status)
        if category:
            clauses.append("category = ?")
            params.append(category)
        if from_date:
            clauses.append("deadline >= ?")
            params.append(from_date)
        if to_date:
            clauses.append("start_date <= ?")
            params.append(to_date)
        sql = f"SELECT * FROM tasks WHERE {' AND '.join(clauses)} ORDER BY deadline ASC, priority DESC, created_at ASC"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
            return _rows_to_dicts(rows)

    def get_task(self, user_id: str, task_id: str, include_deleted: bool = False) -> dict[str, Any] | None:
        sql = "SELECT * FROM tasks WHERE id = ? AND user_id = ?"
        if not include_deleted:
            sql += " AND deleted_at IS NULL"
        with self._lock:
            row = self._conn.execute(sql, (task_id, user_id)).fetchone()
            return _row_to_dict(row)

    def create_task(self, user_id: str, data: dict[str, Any]) -> dict[str, Any]:
        now = utc_now_iso()
        task_id = data.get("id") or str(uuid.uuid4())
        with self._lock, self._conn:
            self._ensure_profile_locked(user_id)
            self._conn.execute(
                """
                INSERT INTO tasks (
                    id, user_id, name, description, category, daily_hours,
                    estimated_minutes, remaining_minutes, start_date, deadline,
                    priority, status, progress_percent, created_at, updated_at, deleted_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                """,
                (
                    task_id,
                    user_id,
                    data["name"],
                    data.get("description", ""),
                    data["category"],
                    float(data["daily_hours"]),
                    int(data["estimated_minutes"]),
                    int(data["remaining_minutes"]),
                    data["start_date"],
                    data["deadline"],
                    int(data["priority"]),
                    data.get("status", "pending"),
                    int(data.get("progress_percent", 0)),
                    now,
                    now,
                ),
            )
            return self.get_task(user_id, task_id)  # type: ignore[return-value]

    def update_task(self, user_id: str, task_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        allowed = {
            "name",
            "description",
            "category",
            "daily_hours",
            "estimated_minutes",
            "remaining_minutes",
            "start_date",
            "deadline",
            "priority",
            "status",
            "progress_percent",
            "timer_started_at",
            "timer_elapsed_seconds",
            "deleted_at",
        }
        clean = {k: v for k, v in updates.items() if k in allowed}
        if not clean:
            return self.get_task(user_id, task_id)
        clean["updated_at"] = utc_now_iso()
        with self._lock, self._conn:
            existing = self.get_task(user_id, task_id)
            if not existing:
                return None
            assignments = ", ".join(f"{k} = ?" for k in clean.keys())
            self._conn.execute(
                f"UPDATE tasks SET {assignments} WHERE id = ? AND user_id = ?", [*clean.values(), task_id, user_id]
            )
            return self.get_task(user_id, task_id, include_deleted=True)

    # --- Task Events ---
    def create_task_event(self, user_id: str, event: dict[str, Any]) -> dict[str, Any]:
        event_id = str(uuid.uuid4())
        now = event.get("occurred_at") or utc_now_iso()
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO task_events (id, user_id, task_id, event_type, old_value, new_value, note, occurred_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    user_id,
                    event["task_id"],
                    event["event_type"],
                    json.dumps(event.get("old_value")) if event.get("old_value") is not None else None,
                    json.dumps(event.get("new_value")) if event.get("new_value") is not None else None,
                    event.get("note", ""),
                    now,
                ),
            )
            row = self._conn.execute("SELECT * FROM task_events WHERE id = ?", (event_id,)).fetchone()
            return _row_to_dict(row)  # type: ignore[return-value]

    def list_task_events(
        self, user_id: str, task_id: str | None = None, from_ts: str | None = None, to_ts: str | None = None
    ) -> list[dict[str, Any]]:
        clauses = ["user_id = ?"]
        params: list[Any] = [user_id]
        if task_id:
            clauses.append("task_id = ?")
            params.append(task_id)
        if from_ts:
            clauses.append("occurred_at >= ?")
            params.append(from_ts)
        if to_ts:
            clauses.append("occurred_at <= ?")
            params.append(to_ts)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM task_events WHERE {' AND '.join(clauses)} ORDER BY occurred_at DESC", params
            ).fetchall()
            return _rows_to_dicts(rows)

    # --- Schedule Sessions ---
    def list_sessions(
        self,
        user_id: str,
        from_ts: str | None = None,
        to_ts: str | None = None,
        statuses: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        clauses = ["user_id = ?"]
        params: list[Any] = [user_id]
        if from_ts:
            clauses.append("end_at >= ?")
            params.append(from_ts)
        if to_ts:
            clauses.append("start_at <= ?")
            params.append(to_ts)
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            clauses.append(f"status IN ({placeholders})")
            params.extend(statuses)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM schedule_sessions WHERE {' AND '.join(clauses)} ORDER BY start_at ASC", params
            ).fetchall()
            return _rows_to_dicts(rows)

    def get_session(self, user_id: str, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM schedule_sessions WHERE id = ? AND user_id = ?", (session_id, user_id)
            ).fetchone()
            return _row_to_dict(row)

    def create_manual_session(
        self,
        user_id: str,
        *,
        task_id: str,
        start_at: str,
        end_at: str,
        planned_minutes: int,
    ) -> dict[str, Any]:
        """Insert a user-confirmed manual session directly into the timetable and bump schedule_version."""
        now = utc_now_iso()
        sess_id = str(uuid.uuid4())
        with self._lock, self._conn:
            prof = self._conn.execute(
                "SELECT schedule_version FROM profiles WHERE id = ?", (user_id,)
            ).fetchone()
            new_ver = (int(prof["schedule_version"]) if prof else 1) + 1
            self._conn.execute(
                """
                INSERT INTO schedule_sessions (
                    id, user_id, task_id, start_at, end_at, planned_minutes,
                    actual_minutes, status, source, schedule_version, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, NULL, 'planned', 'manual', ?, ?)
                """,
                (sess_id, user_id, task_id, start_at, end_at, int(planned_minutes), new_ver, now),
            )
            self._conn.execute(
                "UPDATE profiles SET schedule_version = ?, updated_at = ? WHERE id = ?",
                (new_ver, now, user_id),
            )
            row = self._conn.execute("SELECT * FROM schedule_sessions WHERE id = ?", (sess_id,)).fetchone()
            return _row_to_dict(row)  # type: ignore[return-value]

    def update_session(self, user_id: str, session_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        allowed = {"start_at", "end_at", "planned_minutes", "actual_minutes", "status"}
        clean = {k: v for k, v in updates.items() if k in allowed}
        if not clean:
            return self.get_session(user_id, session_id)
        with self._lock, self._conn:
            assignments = ", ".join(f"{k} = ?" for k in clean.keys())
            self._conn.execute(
                f"UPDATE schedule_sessions SET {assignments} WHERE id = ? AND user_id = ?",
                [*clean.values(), session_id, user_id],
            )
            return self.get_session(user_id, session_id)

    def cancel_task_future_sessions(self, user_id: str, task_id: str, now_iso: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                """
                UPDATE schedule_sessions
                SET status = 'cancelled'
                WHERE user_id = ? AND task_id = ? AND status = 'planned' AND end_at >= ?
                """,
                (user_id, task_id, now_iso),
            )

    def commit_proposal_sessions(
        self,
        user_id: str,
        proposal_id: str,
        expected_version: int,
        proposed_sessions: list[dict[str, Any]],
        preserved_session_ids: set[str],
    ) -> int:
        now = utc_now_iso()
        with self._lock, self._conn:
            prof = self._conn.execute(
                "SELECT schedule_version FROM profiles WHERE id = ?", (user_id,)
            ).fetchone()
            current_version = int(prof["schedule_version"]) if prof else 1
            if current_version != expected_version:
                raise ValueError("VERSION_CONFLICT")
            new_version = current_version + 1
            # Remove/cancel un-protected planned scheduler sessions so only approved future blocks change
            existing = self._conn.execute(
                "SELECT id, status FROM schedule_sessions WHERE user_id = ? AND source = 'scheduler'", (user_id,)
            ).fetchall()
            for row in existing:
                if row["id"] not in preserved_session_ids and row["status"] == "planned":
                    self._conn.execute("DELETE FROM schedule_sessions WHERE id = ?", (row["id"],))
            for s in proposed_sessions:
                if s.get("id") and s["id"] in preserved_session_ids:
                    continue
                self._conn.execute(
                    """
                    INSERT INTO schedule_sessions (
                        id, user_id, task_id, start_at, end_at, planned_minutes,
                        actual_minutes, status, source, schedule_version, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, NULL, 'planned', 'scheduler', ?, ?)
                    """,
                    (
                        s.get("id") or str(uuid.uuid4()),
                        user_id,
                        s["task_id"],
                        s["start_at"],
                        s["end_at"],
                        int(s["planned_minutes"]),
                        new_version,
                        now,
                    ),
                )
            self._conn.execute(
                "UPDATE profiles SET schedule_version = ?, updated_at = ? WHERE id = ?",
                (new_version, now, user_id),
            )
            self._conn.execute(
                "UPDATE schedule_proposals SET status = 'approved', approved_at = ? WHERE id = ? AND user_id = ?",
                (now, proposal_id, user_id),
            )
            # Mark any older pending proposals expired
            self._conn.execute(
                """
                UPDATE schedule_proposals
                SET status = 'expired'
                WHERE user_id = ? AND id != ? AND status = 'pending'
                """,
                (user_id, proposal_id),
            )
            return new_version

    # --- Proposals ---
    def create_proposal(self, user_id: str, data: dict[str, Any]) -> dict[str, Any]:
        prop_id = data.get("id") or str(uuid.uuid4())
        now = utc_now_iso()
        with self._lock, self._conn:
            # Expire previous pending proposals when a fresh proposal is created
            self._conn.execute(
                "UPDATE schedule_proposals SET status = 'expired' WHERE user_id = ? AND status = 'pending'",
                (user_id,),
            )
            self._conn.execute(
                """
                INSERT INTO schedule_proposals (
                    id, user_id, based_on_version, proposal_json, reason_summary,
                    status, created_at, expires_at, approved_at
                ) VALUES (?, ?, ?, ?, ?, 'pending', ?, ?, NULL)
                """,
                (
                    prop_id,
                    user_id,
                    int(data["based_on_version"]),
                    json.dumps(data["proposal_json"]),
                    data.get("reason_summary", ""),
                    now,
                    data["expires_at"],
                ),
            )
            return self.get_proposal(user_id, prop_id)  # type: ignore[return-value]

    def get_proposal(self, user_id: str, proposal_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM schedule_proposals WHERE id = ? AND user_id = ?", (proposal_id, user_id)
            ).fetchone()
            return _row_to_dict(row)

    def get_latest_pending_proposal(self, user_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT * FROM schedule_proposals
                WHERE user_id = ? AND status = 'pending'
                ORDER BY created_at DESC LIMIT 1
                """,
                (user_id,),
            ).fetchone()
            return _row_to_dict(row)

    def reject_proposal(self, user_id: str, proposal_id: str) -> dict[str, Any] | None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE schedule_proposals SET status = 'rejected' WHERE id = ? AND user_id = ? AND status = 'pending'",
                (proposal_id, user_id),
            )
            return self.get_proposal(user_id, proposal_id)

    # --- Notifications ---
    def list_notifications(self, user_id: str, status: str | None = None) -> list[dict[str, Any]]:
        clauses = ["user_id = ?"]
        params: list[Any] = [user_id]
        if status:
            clauses.append("status = ?")
            params.append(status)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM notifications WHERE {' AND '.join(clauses)} ORDER BY scheduled_for DESC", params
            ).fetchall()
            return _rows_to_dicts(rows)

    def create_notification(self, user_id: str, data: dict[str, Any]) -> dict[str, Any] | None:
        notif_id = str(uuid.uuid4())
        now = utc_now_iso()
        with self._lock, self._conn:
            try:
                self._conn.execute(
                    """
                    INSERT INTO notifications (
                        id, user_id, task_id, type, title, body, scheduled_for,
                        sent_at, read_at, dedupe_key, status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?)
                    """,
                    (
                        notif_id,
                        user_id,
                        data.get("task_id"),
                        data["type"],
                        data["title"],
                        data["body"],
                        data["scheduled_for"],
                        data.get("sent_at"),
                        data["dedupe_key"],
                        data.get("status", "sent"),
                        now,
                    ),
                )
            except sqlite3.IntegrityError:
                return None
            row = self._conn.execute("SELECT * FROM notifications WHERE id = ?", (notif_id,)).fetchone()
            return _row_to_dict(row)

    def update_notification(self, user_id: str, notification_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        allowed = {"status", "read_at", "scheduled_for", "sent_at"}
        clean = {k: v for k, v in updates.items() if k in allowed}
        if not clean:
            return None
        with self._lock, self._conn:
            assignments = ", ".join(f"{k} = ?" for k in clean.keys())
            self._conn.execute(
                f"UPDATE notifications SET {assignments} WHERE id = ? AND user_id = ?",
                [*clean.values(), notification_id, user_id],
            )
            row = self._conn.execute(
                "SELECT * FROM notifications WHERE id = ? AND user_id = ?", (notification_id, user_id)
            ).fetchone()
            return _row_to_dict(row)

    # --- Push Subscriptions ---
    def upsert_push_subscription(self, user_id: str, data: dict[str, Any]) -> dict[str, Any]:
        now = utc_now_iso()
        sub_id = str(uuid.uuid4())
        with self._lock, self._conn:
            existing = self._conn.execute(
                "SELECT id FROM push_subscriptions WHERE user_id = ? AND endpoint = ?",
                (user_id, data["endpoint"]),
            ).fetchone()
            if existing:
                sub_id = existing["id"]
                self._conn.execute(
                    """
                    UPDATE push_subscriptions
                    SET p256dh = ?, auth_secret = ?, revoked_at = NULL
                    WHERE id = ?
                    """,
                    (data["p256dh"], data["auth_secret"], sub_id),
                )
            else:
                self._conn.execute(
                    """
                    INSERT INTO push_subscriptions (id, user_id, endpoint, p256dh, auth_secret, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (sub_id, user_id, data["endpoint"], data["p256dh"], data["auth_secret"], now),
                )
            row = self._conn.execute("SELECT * FROM push_subscriptions WHERE id = ?", (sub_id,)).fetchone()
            res = _row_to_dict(row)
            assert res is not None
            return {"id": res["id"], "endpoint": res["endpoint"], "created_at": res["created_at"]}

    def revoke_push_subscription(self, user_id: str, sub_id: str) -> bool:
        now = utc_now_iso()
        with self._lock, self._conn:
            cur = self._conn.execute(
                "UPDATE push_subscriptions SET revoked_at = ? WHERE id = ? AND user_id = ?",
                (now, sub_id, user_id),
            )
            return cur.rowcount > 0

    def list_push_subscriptions(self, user_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, endpoint, created_at, last_success_at FROM push_subscriptions WHERE user_id = ? AND revoked_at IS NULL",
                (user_id,),
            ).fetchall()
            return _rows_to_dicts(rows)

    def list_push_subscriptions_with_secrets(self, user_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, endpoint, p256dh, auth_secret, created_at, last_success_at
                FROM push_subscriptions
                WHERE user_id = ? AND revoked_at IS NULL
                """,
                (user_id,),
            ).fetchall()
            return _rows_to_dicts(rows)

    def mark_push_subscription_success(self, sub_id: str) -> None:
        now = utc_now_iso()
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE push_subscriptions SET last_success_at = ? WHERE id = ?",
                (now, sub_id),
            )

    # --- Feedback ---
    def create_feedback(self, user_id: str, data: dict[str, Any]) -> dict[str, Any]:
        fb_id = str(uuid.uuid4())
        now = utc_now_iso()
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO user_feedback (id, user_id, task_id, proposal_id, rating, comment, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (fb_id, user_id, data.get("task_id"), data.get("proposal_id"), int(data["rating"]), data.get("comment", ""), now),
            )
            row = self._conn.execute("SELECT * FROM user_feedback WHERE id = ?", (fb_id,)).fetchone()
            return _row_to_dict(row)  # type: ignore[return-value]

    def list_feedback(self, user_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM user_feedback WHERE user_id = ? ORDER BY created_at DESC", (user_id,)
            ).fetchall()
            return _rows_to_dicts(rows)

    # --- Chat ---
    def get_or_create_chat_session(self, user_id: str) -> dict[str, Any]:
        with self._lock, self._conn:
            self._ensure_profile_locked(user_id)
            row = self._conn.execute(
                "SELECT * FROM chat_sessions WHERE user_id = ? ORDER BY updated_at DESC LIMIT 1", (user_id,)
            ).fetchone()
            if row:
                return _row_to_dict(row)  # type: ignore[return-value]
            sess_id = str(uuid.uuid4())
            now = utc_now_iso()
            self._conn.execute(
                "INSERT INTO chat_sessions (id, user_id, title, created_at, updated_at) VALUES (?, ?, 'Assistant Chat', ?, ?)",
                (sess_id, user_id, now, now),
            )
            row = self._conn.execute("SELECT * FROM chat_sessions WHERE id = ?", (sess_id,)).fetchone()
            return _row_to_dict(row)  # type: ignore[return-value]

    def list_chat_messages(self, user_id: str, session_id: str, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM chat_messages
                WHERE user_id = ? AND session_id = ?
                ORDER BY created_at ASC LIMIT ?
                """,
                (user_id, session_id, limit),
            ).fetchall()
            return _rows_to_dicts(rows)

    def create_chat_message(self, user_id: str, data: dict[str, Any]) -> dict[str, Any]:
        msg_id = str(uuid.uuid4())
        now = utc_now_iso()
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO chat_messages (id, user_id, session_id, role, content, detected_language, intent, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    msg_id,
                    user_id,
                    data["session_id"],
                    data["role"],
                    data["content"],
                    data.get("detected_language", "en"),
                    data.get("intent"),
                    now,
                ),
            )
            self._conn.execute(
                "UPDATE chat_sessions SET updated_at = ? WHERE id = ? AND user_id = ?",
                (now, data["session_id"], user_id),
            )
            row = self._conn.execute("SELECT * FROM chat_messages WHERE id = ?", (msg_id,)).fetchone()
            return _row_to_dict(row)  # type: ignore[return-value]

    def clear_chat_messages(self, user_id: str) -> int:
        """Delete all stored chat messages for a single user so no history accumulates across logins."""
        with self._lock, self._conn:
            cur = self._conn.execute("DELETE FROM chat_messages WHERE user_id = ?", (user_id,))
            return int(cur.rowcount or 0)

    # --- Idempotency (offline sync) ---
    def get_idempotency(self, user_id: str, idem_key: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT response_json FROM idempotency_keys WHERE user_id = ? AND idem_key = ?",
                (user_id, idem_key),
            ).fetchone()
            if not row:
                return None
            return json.loads(row["response_json"])

    def save_idempotency(self, user_id: str, idem_key: str, response: dict[str, Any]) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO idempotency_keys (user_id, idem_key, response_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (user_id, idem_key, json.dumps(response), utc_now_iso()),
            )

    # --- Export & Delete ---
    def export_user_data(self, user_id: str) -> dict[str, Any]:
        with self._lock:
            profile = self.get_profile(user_id)
            avail = self.get_availability(user_id)
            tasks = self.list_tasks(user_id, include_deleted=True)
            events = self.list_task_events(user_id)
            sessions = self.list_sessions(user_id)
            proposals = _rows_to_dicts(
                self._conn.execute(
                    "SELECT * FROM schedule_proposals WHERE user_id = ? ORDER BY created_at DESC", (user_id,)
                ).fetchall()
            )
            notifications = self.list_notifications(user_id)
            feedback = self.list_feedback(user_id)
            chat_sessions = _rows_to_dicts(
                self._conn.execute("SELECT * FROM chat_sessions WHERE user_id = ?", (user_id,)).fetchall()
            )
            chat_messages = _rows_to_dicts(
                self._conn.execute("SELECT * FROM chat_messages WHERE user_id = ?", (user_id,)).fetchall()
            )
            return {
                "exported_at": utc_now_iso(),
                "profile": profile,
                "availability_windows": avail["windows"],
                "fixed_commitments": avail["fixed_commitments"],
                "tasks": tasks,
                "task_events": events,
                "schedule_sessions": sessions,
                "schedule_proposals": proposals,
                "notifications": notifications,
                "user_feedback": feedback,
                "chat_sessions": chat_sessions,
                "chat_messages": chat_messages,
            }

    def delete_user_account(self, user_id: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM idempotency_keys WHERE user_id = ?", (user_id,))
            self._conn.execute("DELETE FROM profiles WHERE id = ?", (user_id,))
            self._conn.execute("DELETE FROM local_users WHERE id = ?", (user_id,))

    def list_all_user_ids(self) -> list[str]:
        with self._lock:
            rows = self._conn.execute("SELECT id FROM profiles").fetchall()
            return [r["id"] for r in rows]


class SupabaseStore:
    """Supabase PostgREST client enforcing user-scoped JWTs / RLS and service-role for worker."""

    def __init__(self, settings: Settings) -> None:
        self.url = settings.supabase_url.rstrip("/")
        self.anon_key = settings.supabase_anon_key
        self.service_key = settings.supabase_service_role_key
        self._client = httpx.Client(timeout=15.0)

    def _headers(self, jwt_token: str | None = None, service: bool = False) -> dict[str, str]:
        key = self.service_key if service and self.service_key else self.anon_key
        token = self.service_key if service and self.service_key else (jwt_token or self.anon_key)
        return {
            "apikey": key,
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }

    def request(
        self,
        method: str,
        table: str,
        *,
        jwt_token: str | None = None,
        service: bool = False,
        params: dict[str, Any] | None = None,
        json_body: Any = None,
    ) -> Any:
        resp = self._client.request(
            method,
            f"{self.url}/rest/v1/{table}",
            headers=self._headers(jwt_token, service=service),
            params=params,
            json=json_body,
        )
        resp.raise_for_status()
        if not resp.content:
            return None
        return resp.json()


_sqlite_store: SQLiteStore | None = None
_store_lock = threading.Lock()


def get_store(settings: Settings | None = None) -> SQLiteStore:
    global _sqlite_store
    cfg = settings or get_settings()
    with _store_lock:
        if _sqlite_store is None or _sqlite_store.db_path != cfg.sqlite_path:
            _sqlite_store = SQLiteStore(cfg.sqlite_path)
        return _sqlite_store


def reset_store_for_tests(db_path: str) -> SQLiteStore:
    global _sqlite_store
    with _store_lock:
        if _sqlite_store is not None:
            _sqlite_store.close()
        _sqlite_store = SQLiteStore(db_path)
        return _sqlite_store
