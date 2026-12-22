from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BASE_DIR.parent
load_dotenv(ROOT_DIR / ".env")
load_dotenv(BASE_DIR / ".env")


def _resolve_sqlite_path() -> str:
    raw = os.getenv("SQLITE_PATH", "").strip()
    if not raw:
        return str(BASE_DIR / "data" / "app.db")
    p = Path(raw)
    if not p.is_absolute():
        p = (BASE_DIR / p).resolve()
    return str(p)


@dataclass(frozen=True)
class Settings:
    app_name: str = "AI-Powered Adaptive Lifestyle and Management System"
    api_prefix: str = "/api/v1"
    app_env: str = field(default_factory=lambda: os.getenv("APP_ENV", "development"))
    database_mode: str = field(default_factory=lambda: os.getenv("DATABASE_MODE", "sqlite").lower())
    sqlite_path: str = field(default_factory=_resolve_sqlite_path)
    local_jwt_secret: str = field(
        default_factory=lambda: os.getenv("LOCAL_JWT_SECRET", "dev-local-adaptive-lifestyle-secret-key-2026")
    )
    supabase_url: str = field(default_factory=lambda: os.getenv("SUPABASE_URL", "").rstrip("/"))
    supabase_anon_key: str = field(default_factory=lambda: os.getenv("SUPABASE_ANON_KEY", ""))
    supabase_service_role_key: str = field(
        default_factory=lambda: os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    )
    supabase_jwt_secret: str = field(default_factory=lambda: os.getenv("SUPABASE_JWT_SECRET", ""))
    ollama_base_url: str = field(
        default_factory=lambda: os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    )
    ollama_model: str = field(default_factory=lambda: os.getenv("OLLAMA_MODEL", "phi4-mini:latest"))
    firebase_project_id: str = field(default_factory=lambda: os.getenv("FIREBASE_PROJECT_ID", "").strip())
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip())
    groq_api_key: str = field(default_factory=lambda: os.getenv("GROQ_API_KEY", "").strip())
    groq_stt_model: str = field(
        default_factory=lambda: os.getenv("GROQ_STT_MODEL", "whisper-large-v3-turbo").strip()
    )
    whisper_model: str = field(
        default_factory=lambda: os.getenv("WHISPER_MODEL", "small.en")
    )
    smtp_host: str = field(default_factory=lambda: os.getenv("SMTP_HOST", "smtp.gmail.com").strip())
    smtp_port: int = field(default_factory=lambda: int(os.getenv("SMTP_PORT", "587") or "587"))
    smtp_user: str = field(default_factory=lambda: os.getenv("SMTP_USER", "").strip())
    smtp_password: str = field(default_factory=lambda: os.getenv("SMTP_PASSWORD", "").strip())
    smtp_from_email: str = field(default_factory=lambda: os.getenv("SMTP_FROM_EMAIL", "").strip())
    brevo_api_key: str = field(default_factory=lambda: os.getenv("BREVO_API_KEY", "").strip())
    brevo_from_email: str = field(default_factory=lambda: os.getenv("BREVO_FROM_EMAIL", "").strip())
    brevo_from_name: str = field(default_factory=lambda: os.getenv("BREVO_FROM_NAME", "AdaptiveLife").strip())
    resend_api_key: str = field(default_factory=lambda: os.getenv("RESEND_API_KEY", "").strip())
    resend_from_email: str = field(
        default_factory=lambda: os.getenv("RESEND_FROM_EMAIL", "AdaptiveLife <onboarding@resend.dev>").strip()
    )
    tts_voice: str = field(
        default_factory=lambda: os.getenv("TTS_VOICE", "en-US-GuyNeural").strip()
    )
    whisper_cache_dir: str = field(
        default_factory=lambda: os.getenv(
            "WHISPER_CACHE_DIR",
            r"P:\ai_cache\faster-whisper" if Path("P:\\").exists() else "",
        ).strip()
    )
    vapid_public_key: str = field(default_factory=lambda: os.getenv("VAPID_PUBLIC_KEY", ""))
    vapid_private_key: str = field(default_factory=lambda: os.getenv("VAPID_PRIVATE_KEY", ""))
    vapid_subject: str = field(
        default_factory=lambda: os.getenv("VAPID_SUBJECT", "mailto:admin@example.com")
    )
    cors_origins: list[str] = field(
        default_factory=lambda: [
            origin.strip()
            for origin in os.getenv(
                "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://localhost:8000"
            ).split(",")
            if origin.strip()
        ]
    )
    enable_scheduler_worker: bool = field(
        default_factory=lambda: os.getenv("ENABLE_SCHEDULER_WORKER", "true").lower() == "true"
    )
    disable_local_whisper: bool = field(
        default_factory=lambda: os.getenv("DISABLE_LOCAL_WHISPER", "false").lower() == "true"
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
