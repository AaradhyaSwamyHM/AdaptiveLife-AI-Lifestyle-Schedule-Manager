from __future__ import annotations

import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.chatbot.intent_router import process_chat_message
from app.chatbot.ollama_client import get_ollama_status
from app.chatbot.rag_engine import build_user_rag_corpus, retrieve_user_context
from app.chatbot.speech_service import (
    ALLOWED_TTS_VOICES,
    get_loaded_whisper_model_name,
    is_tts_available,
    is_whisper_available,
    synthesize_speech_bytes,
    transcribe_audio_bytes,
)
from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.db import get_store
from app.models.schemas import (
    ChatMessageRequest,
    NotificationUpdateRequest,
    PushSubscriptionRequest,
)
from app.services.push_service import get_public_vapid_key, send_web_push
from app.workers.reminder_worker import evaluate_user_reminders

chat_router = APIRouter(prefix="/chat", tags=["chatbot"])
notif_router = APIRouter(prefix="/notifications", tags=["notifications"])

_rate_buckets: dict[str, list[float]] = defaultdict(list)


def _check_rate_limit(user_id: str, max_per_minute: int = 30) -> None:
    now = time.monotonic()
    window = [ts for ts in _rate_buckets[user_id] if now - ts < 60.0]
    if len(window) >= max_per_minute:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many chat requests. Please wait a moment and try again.",
        )
    window.append(now)
    _rate_buckets[user_id] = window


@chat_router.get("/messages")
def list_chat_messages(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    session = store.get_or_create_chat_session(user.user_id)
    messages = store.list_chat_messages(user.user_id, session["id"], limit=60)
    ollama_status = get_ollama_status(settings)
    return {
        "session_id": session["id"],
        "assistant_name": "TARS",
        "ollama_available": ollama_status["available"],
        "ollama_model": ollama_status.get("model"),
        "whisper_available": is_whisper_available() or bool((settings.groq_api_key or "").strip()),
        "whisper_model": get_loaded_whisper_model_name(settings),
        "tts_available": is_tts_available(),
        "tts_voices": ALLOWED_TTS_VOICES,
        "messages": messages,
    }


@chat_router.delete("/messages")
def clear_chat_history(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Wipe stored TARS conversation history for the current user (no cross-login chat bloat)."""
    store = get_store(settings)
    deleted = store.clear_chat_messages(user.user_id)
    return {"cleared": True, "deleted_count": deleted}


class TtsRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=600)
    voice: Optional[str] = None
    rate: Optional[str] = None


@chat_router.post("/tts")
async def synthesize_chat_voice(
    payload: TtsRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Return natural neural English speech audio (MP3) via free edge-tts."""
    _check_rate_limit(user.user_id, max_per_minute=40)
    if not is_tts_available():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Neural TTS (edge-tts) is not installed on the server.",
        )
    import anyio

    try:
        audio_mp3 = await anyio.to_thread.run_sync(
            lambda: synthesize_speech_bytes(payload.text, voice=payload.voice, rate=payload.rate, settings=settings)
        )
        return Response(
            content=audio_mp3,
            media_type="audio/mpeg",
            headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Neural voice temporarily unavailable: {exc}",
        ) from exc


@chat_router.get("/rag/index")
def inspect_rag_index(
    q: Optional[str] = Query(default=None, description="Optional query to score top-K chunks"),
    top_k: int = Query(default=6, ge=1, le=20),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Inspect the current user's live RAG knowledge index (and optional retrieval hits)."""
    store = get_store(settings)
    if q and q.strip():
        res = retrieve_user_context(store, user.user_id, query=q.strip(), top_k=top_k)
        return {
            "mode": "query",
            "query": q.strip(),
            "total_indexed": res["total_indexed"],
            "sources": res["sources"],
        }
    chunks = build_user_rag_corpus(store, user.user_id)
    return {
        "mode": "index",
        "total_indexed": len(chunks),
        "sources": [c.to_public_dict() for c in chunks],
    }


@chat_router.post("/transcribe")
async def transcribe_chat_audio(
    file: UploadFile = File(...),
    language: Optional[str] = Form(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    _check_rate_limit(user.user_id)
    if not is_whisper_available() and not (settings.groq_api_key or "").strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Speech-to-text is not configured. Set GROQ_API_KEY or install local faster-whisper.",
        )
    audio_bytes = await file.read()
    if not audio_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Audio file is empty.")
    if len(audio_bytes) > 15 * 1024 * 1024:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Audio file exceeds 15 MB limit.")

    import anyio

    store = get_store(settings)
    profile = store.get_profile(user.user_id)
    default_lang = str(profile.get("language") or "en").lower()[:2]

    try:
        return await anyio.to_thread.run_sync(
            lambda: transcribe_audio_bytes(
                audio_bytes,
                filename=file.filename or "speech.webm",
                language=language,
                default_language=default_lang,
                settings=settings,
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Local transcription unavailable: {exc}",
        ) from exc


@chat_router.post("/messages")
def send_chat_message(
    payload: ChatMessageRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    _check_rate_limit(user.user_id)
    store = get_store(settings)
    return process_chat_message(
        store,
        user.user_id,
        message=payload.message,
        preferred_language=payload.language,
        confirm_action=payload.confirm_action,
        style=payload.style,
        humor_level=payload.humor_level,
        custom_instructions=payload.custom_instructions,
    )


@notif_router.get("")
def list_notifications(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    evaluate: bool = Query(default=True),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    if evaluate:
        evaluate_user_reminders(store, user.user_id)
    items = store.list_notifications(user.user_id, status=status_filter)
    unread_count = sum(1 for n in items if n.get("read_at") is None and n.get("status") not in ("dismissed", "read"))
    return {"items": items, "unread_count": unread_count}


@notif_router.patch("/{notification_id}")
def update_notification(
    notification_id: str,
    payload: NotificationUpdateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    updates: dict[str, object] = {}
    if payload.action == "read":
        updates = {"status": "read", "read_at": now_iso}
    elif payload.action == "unread":
        updates = {"status": "sent", "read_at": None}
    elif payload.action == "dismiss":
        updates = {"status": "dismissed", "read_at": now_iso}
    elif payload.action == "snooze":
        profile = store.get_profile(user.user_id)
        default_snooze = int((profile.get("notification_settings") or {}).get("snooze_minutes", 10))
        mins = payload.snooze_minutes or default_snooze
        updates = {"status": "queued", "scheduled_for": (now + timedelta(minutes=mins)).isoformat(), "read_at": None}
    updated = store.update_notification(user.user_id, notification_id, updates)
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found.")
    return updated


@notif_router.get("/vapid-public-key")
def read_vapid_public_key(
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Return the server's public VAPID key for Web Push subscription."""
    return {"public_key": get_public_vapid_key(settings), "configured": True}


@notif_router.post("/test")
def send_test_notification(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    now_iso = datetime.now(timezone.utc).isoformat()
    row = store.create_notification(
        user.user_id,
        {
            "type": "test_reminder",
            "title": "AdaptiveLife Test Reminder",
            "body": "Background Web Push notifications are active — alerts will reach you even when the app is closed.",
            "scheduled_for": now_iso,
            "sent_at": now_iso,
            "dedupe_key": f"test:{now_iso}",
            "status": "sent",
        },
    )
    push_result = send_web_push(store, user.user_id, row, settings=settings) if row else {"sent": 0, "failed": 0, "subscriptions": 0}
    return {"notification": row, "push_result": push_result}


@notif_router.get("/subscriptions")
def list_user_push_subscriptions(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    items = store.list_push_subscriptions(user.user_id)
    return {"count": len(items), "items": items}


@notif_router.post("/subscriptions", status_code=status.HTTP_201_CREATED)
def register_push_subscription(
    payload: PushSubscriptionRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    return store.upsert_push_subscription(user.user_id, payload.model_dump())


@notif_router.delete("/subscriptions/{sub_id}")
def revoke_push_subscription(
    sub_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    ok = store.revoke_push_subscription(user.user_id, sub_id)
    if not ok:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Push subscription not found.")
    return {"revoked": True, "id": sub_id}
