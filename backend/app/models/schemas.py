from __future__ import annotations

from datetime import date, datetime, time
import re
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.tz import normalize_timezone_name

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


def _validate_email_address(v: str) -> str:
    cleaned = v.strip().lower()
    if not _EMAIL_RE.match(cleaned) or ".." in cleaned:
        raise ValueError("Please enter a valid email address (e.g. yourname@gmail.com).")
    return cleaned

TaskCategory = Literal[
    "Academics",
    "Personal Growth",
    "Technical Skills",
    "Health & Fitness",
    "Career Development",
    "Projects",
    "Hobbies & Interests",
    "Daily Routine",
    "Other",
]

TaskStatus = Literal["pending", "in_progress", "completed", "delayed", "skipped"]
SessionStatus = Literal["planned", "in_progress", "completed", "skipped", "cancelled"]
ProposalStatus = Literal["pending", "approved", "rejected", "expired"]
TaskActionType = Literal["start", "pause", "sync_timer", "complete", "delay", "skip", "update_progress"]


# --- Auth ---
class AuthRegisterRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=6, max_length=128)
    full_name: str = Field(default="", max_length=120)

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return _validate_email_address(v)


class AuthLoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)


class AuthRecoverRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    new_password: str = Field(..., min_length=6, max_length=128)


class AuthOtpRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)

    @field_validator("email")
    @classmethod
    def check_otp_email(cls, v: str) -> str:
        return _validate_email_address(v)


class RegisterOtpVerifyRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    otp: str = Field(..., min_length=6, max_length=6)
    password: str = Field(..., min_length=6, max_length=128)
    full_name: str = Field(default="", max_length=120)

    @field_validator("email")
    @classmethod
    def check_reg_verify_email(cls, v: str) -> str:
        return _validate_email_address(v)

    @field_validator("otp")
    @classmethod
    def check_reg_otp_digits(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned.isdigit() or len(cleaned) != 6:
            raise ValueError("OTP must be a 6-digit number.")
        return cleaned


class AuthOtpVerifyRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    otp: str = Field(..., min_length=6, max_length=6)

    @field_validator("email")
    @classmethod
    def check_verify_email(cls, v: str) -> str:
        return v.strip().lower()

    @field_validator("otp")
    @classmethod
    def check_otp_digits(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned.isdigit() or len(cleaned) != 6:
            raise ValueError("OTP must be a 6-digit number.")
        return cleaned


# --- Profile & Availability ---
class NotificationSettings(BaseModel):
    enabled: bool = True
    lead_minutes: Literal[5, 10, 15, 30, 60] = 15
    snooze_minutes: int = Field(default=10, ge=5, le=60)
    sound: bool = True
    vibration: bool = True
    require_interaction: bool = True
    quiet_start: str = "23:00"
    quiet_end: str = "06:30"
    urgent_during_quiet: bool = True
    types: dict[str, bool] = Field(default_factory=dict)
    categories: dict[str, bool] = Field(default_factory=dict)


class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, max_length=120)
    role: Optional[Literal["student", "professional"]] = None
    interests: Optional[list[str]] = None
    hobbies: Optional[list[str]] = None
    goals: Optional[list[str]] = None
    timezone: Optional[str] = Field(default=None, max_length=64)
    language: Optional[Literal["en", "kn", "hi"]] = None
    voice_enabled: Optional[bool] = None
    theme: Optional[
        Literal[
            "light",
            "ocean-light",
            "sage-light",
            "rose-light",
            "dark",
            "forest-dark",
            "sunset-dark",
            "amoled",
        ]
    ] = None
    wake_time: Optional[str] = None
    sleep_time: Optional[str] = None
    preferred_start: Optional[str] = None
    preferred_end: Optional[str] = None
    min_session_minutes: Optional[int] = Field(default=None, ge=10, le=120)
    max_session_minutes: Optional[int] = Field(default=None, ge=15, le=240)
    break_minutes: Optional[int] = Field(default=None, ge=0, le=60)
    learning_enabled: Optional[bool] = None
    notification_settings: Optional[NotificationSettings] = None

    @field_validator("timezone")
    @classmethod
    def check_timezone(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return normalize_timezone_name(v)

    @field_validator("wake_time", "sleep_time", "preferred_start", "preferred_end")
    @classmethod
    def check_hhmm(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        time.fromisoformat(v[:5])
        return v[:5]


class AvailabilityWindowInput(BaseModel):
    id: Optional[str] = None
    weekday: int = Field(..., ge=0, le=6)
    start_time: str
    end_time: str
    is_available: bool = True
    label: str = Field(default="Available", max_length=100)

    @model_validator(mode="after")
    def validate_times(self) -> "AvailabilityWindowInput":
        st = time.fromisoformat(self.start_time[:5])
        et = time.fromisoformat(self.end_time[:5])
        if et <= st:
            raise ValueError("Availability end_time must be after start_time.")
        self.start_time = st.strftime("%H:%M")
        self.end_time = et.strftime("%H:%M")
        return self


class FixedCommitmentInput(BaseModel):
    id: Optional[str] = None
    title: str = Field(..., min_length=1, max_length=120)
    start_at: str
    end_at: str
    recurrence_rule: Optional[str] = Field(default=None, max_length=120)
    is_active: bool = True

    @model_validator(mode="after")
    def validate_range(self) -> "FixedCommitmentInput":
        st = datetime.fromisoformat(self.start_at.replace("Z", "+00:00"))
        et = datetime.fromisoformat(self.end_at.replace("Z", "+00:00"))
        if et <= st:
            raise ValueError("Commitment end_at must be after start_at.")
        return self


class AvailabilityUpdateRequest(BaseModel):
    windows: list[AvailabilityWindowInput]
    fixed_commitments: list[FixedCommitmentInput] = Field(default_factory=list)


# --- Tasks ---
class TaskCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    description: str = Field(default="", max_length=1000)
    category: TaskCategory
    daily_hours: float = Field(..., gt=0, le=24)
    start_date: date
    deadline: date
    priority: int = Field(..., ge=1, le=5)

    @model_validator(mode="after")
    def validate_dates(self) -> "TaskCreateRequest":
        if self.deadline < self.start_date:
            raise ValueError("Deadline cannot precede start date.")
        return self


class TaskUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=160)
    description: Optional[str] = Field(default=None, max_length=1000)
    category: Optional[TaskCategory] = None
    daily_hours: Optional[float] = Field(default=None, gt=0, le=24)
    start_date: Optional[date] = None
    deadline: Optional[date] = None
    priority: Optional[int] = Field(default=None, ge=1, le=5)
    progress_percent: Optional[int] = Field(default=None, ge=0, le=100)


class TaskActionRequest(BaseModel):
    action: TaskActionType
    session_id: Optional[str] = None
    actual_minutes: Optional[int] = Field(default=None, ge=0, le=1440)
    delay_minutes: Optional[int] = Field(default=None, ge=1, le=1440)
    progress_percent: Optional[int] = Field(default=None, ge=0, le=100)
    reason: str = Field(default="", max_length=300)


# --- Schedule & Proposals ---
class ProposalGenerateRequest(BaseModel):
    trigger_reason: str = Field(default="Manual schedule generation", max_length=200)
    horizon_days: int = Field(default=7, ge=1, le=21)


class ProposalDecisionRequest(BaseModel):
    comment: str = Field(default="", max_length=300)


# --- Chatbot ---
class ChatMessageRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    language: Optional[Literal["en", "kn", "hi"]] = None
    confirm_action: Optional[dict[str, Any]] = None
    style: Optional[Literal["balanced", "concise", "friendly", "coach"]] = None
    humor_level: Optional[int] = Field(default=None, ge=0, le=100)
    custom_instructions: Optional[str] = Field(default=None, max_length=400)


# --- Notifications ---
class PushSubscriptionRequest(BaseModel):
    endpoint: str = Field(..., min_length=10, max_length=1000)
    p256dh: str = Field(..., min_length=10, max_length=500)
    auth_secret: str = Field(..., min_length=6, max_length=500)


class NotificationUpdateRequest(BaseModel):
    action: Literal["read", "unread", "dismiss", "snooze"]
    snooze_minutes: Optional[int] = Field(default=None, ge=5, le=120)


# --- Feedback & Account ---
class FeedbackCreateRequest(BaseModel):
    task_id: Optional[str] = None
    proposal_id: Optional[str] = None
    rating: int = Field(..., ge=1, le=5)
    comment: str = Field(default="", max_length=1000)


class AccountDeleteRequest(BaseModel):
    confirmation: str
    password: Optional[str] = Field(default=None, max_length=128)

    @field_validator("confirmation")
    @classmethod
    def check_confirmation(cls, v: str) -> str:
        if v.strip().upper() != "DELETE":
            raise ValueError("Confirmation text must be DELETE.")
        return v
