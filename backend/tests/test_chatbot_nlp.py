from __future__ import annotations

from datetime import date, timedelta

from app.chatbot.intent_router import (
    _extract_draft_task_name,
    _extract_hours,
    _extract_minutes_from_delay,
    _find_matching_tasks,
    classify_intent_with_confidence,
)
from app.chatbot.nlp_model import predict_intent_ml, predict_routine_topic_ml
from app.chatbot.ollama_client import (
    _build_chat_payload,
    _normalize_base_url,
    resolve_active_model,
)


def test_ollama_prefers_phi4_mini_for_fast_english():
    assert _normalize_base_url("http://localhost:11434/") == "http://127.0.0.1:11434"
    assert resolve_active_model(["qwen3.5:4b", "phi4-mini:latest"], "phi4-mini:latest") == "phi4-mini:latest"
    assert resolve_active_model(["qwen3.5:4b", "phi4-mini:latest"], "missing:model") == "phi4-mini:latest"
    assert resolve_active_model(["qwen3.5:4b"], "phi4-mini:latest") == "qwen3.5:4b"

    payload_phi = _build_chat_payload(
        model="phi4-mini:latest",
        messages=[{"role": "user", "content": "hi"}],
        temperature=0.0,
        num_predict=100,
    )
    assert "think" not in payload_phi
    assert payload_phi["keep_alive"] == "15m"


def test_tars_english_accents_slang_and_social_intents():
    cases = [
        ("Hey TARS, good morning!", "GREETING"),
        ("yo what's up", "GREETING"),
        ("Thanks a ton, cheers mate!", "GRATITUDE"),
        ("you rock tars", "GRATITUDE"),
        ("Gotta go, catch you later", "FAREWELL"),
        ("good night tars", "FAREWELL"),
        ("What's your humor setting?", "SMALL_TALK"),
        ("I'm exhausted today", "SMALL_TALK"),
        ("Show my weekly progress", "SHOW_WEEKLY_PROGRESS"),
        ("weakly progress", "SHOW_WEEKLY_PROGRESS"),
        ("What's on my plate today?", "SHOW_TODAY_SCHEDULE"),
        ("Tell me my mini project time on Monday", "SHOW_TODAY_SCHEDULE"),
        ("Give me a productivity summary", "PRODUCTIVITY_SUMMARY"),
        ("Tell me my sleep timings", "SHOW_DAILY_ROUTINE"),
        ("When is my lunchtime?", "SHOW_DAILY_ROUTINE"),
        ("What are my hobbies?", "SHOW_DAILY_ROUTINE"),
        ("Update my study schedule", "UPDATE_SCHEDULE"),
        ("Reschedule a task", "RESCHEDULE_TASK"),
        ("prepone my assignment to morning", "RESCHEDULE_TASK"),
        ("Lemme add python revision for 2 hours tomorrow", "ADD_TASK"),
        ("I knocked out my DSA assignment", "MARK_COMPLETE"),
        ("Crushed my mini project", "MARK_COMPLETE"),
        ("Bump my workout back by 30 minutes", "DELAY_TASK"),
        ("Change my sleep time to 11:30 PM", "MODIFY_TIMETABLE"),
        ("Add breakfast from 7:30 AM to 8 AM", "MODIFY_TIMETABLE"),
        ("Remove evening break", "MODIFY_TIMETABLE"),
        ("Move mini project to 4 PM", "MODIFY_TIMETABLE"),
        ("Approve the schedule", "MODIFY_TIMETABLE"),
    ]
    for msg, expected in cases:
        intent, conf = classify_intent_with_confidence(msg)
        assert intent == expected, f"Failed for '{msg}': got {intent} ({conf})"
        assert conf >= 0.40

    assert _extract_draft_task_name("i wanna add task") == ""
    assert _extract_hours("2 hours study") == 2.0
    assert _extract_hours("45 mins workout") == 0.75
    assert _extract_hours("half an hour reading") == 0.5
    assert _extract_minutes_from_delay("delay by 1.5 hours") == 90
    assert "Operating Systems revision" in _extract_draft_task_name("Add Operating Systems revision for 2 hours tomorrow")

    tasks = [
        {"id": "1", "name": "Prepare DSA assignment", "status": "pending"},
        {"id": "2", "name": "Morning Yoga", "status": "completed"},
    ]
    assert [t["id"] for t in _find_matching_tasks("I knocked out dsa asignmnt", tasks)] == ["1"]

    ml_i, ml_c = predict_intent_ml("tell my sleep timings")
    assert ml_i == "SHOW_DAILY_ROUTINE" and ml_c > 0.3
    ml_t, ml_tc = predict_routine_topic_ml("tell me lunch time")
    assert ml_t == "lunch" and ml_tc > 0.3


def test_tars_timetable_modifications_and_targeted_routine_qa(client):
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": "tars@example.com", "password": "Password123!", "full_name": "Arya"},
    )
    assert resp.status_code == 201
    hdr = {"Authorization": f"Bearer {resp.json()['access_token']}"}

    client.put(
        "/api/v1/me",
        headers=hdr,
        json={"wake_time": "06:30", "sleep_time": "23:00", "hobbies": ["chess", "music"], "goals": ["good marks"], "timezone": "Asia/Kolkata"},
    )
    client.put(
        "/api/v1/availability",
        headers=hdr,
        json={
            "windows": [{"weekday": 0, "start_time": "08:00", "end_time": "22:00", "is_active": True}],
            "fixed_commitments": [
                {"title": "college", "start_at": "2026-12-20T02:30:00Z", "end_at": "2026-12-20T07:00:00Z", "recurrence_rule": "DAILY", "is_active": True},
                {"title": "launch", "start_at": "2026-12-20T07:00:00Z", "end_at": "2026-12-20T07:30:00Z", "recurrence_rule": "DAILY", "is_active": True},
                {"title": "evening break", "start_at": "2026-12-20T12:00:00Z", "end_at": "2026-12-20T13:00:00Z", "recurrence_rule": "DAILY", "is_active": True},
            ],
        },
    )

    today = date.today().isoformat()
    tomorrow = (date.today() + timedelta(days=3)).isoformat()
    client.post(
        "/api/v1/tasks",
        headers=hdr,
        json={"name": "mini project", "description": "PWA", "category": "Projects", "daily_hours": 1.5, "start_date": today, "deadline": tomorrow, "priority": 5},
    )

    # Crisp targeted answers (no wall of text)
    r_sleep = client.post("/api/v1/chat/messages", headers=hdr, json={"message": "tell my sleep timings"})
    assert r_sleep.status_code == 200
    assert "11:00 PM" in r_sleep.json()["message"]["content"]
    assert "college" not in r_sleep.json()["message"]["content"].lower()

    r_lunch = client.post("/api/v1/chat/messages", headers=hdr, json={"message": "when is my lunch time?"})
    assert "12:30 PM to 1:00 PM" in r_lunch.json()["message"]["content"]

    # Add breakfast directly via TARS
    r_bf = client.post("/api/v1/chat/messages", headers=hdr, json={"message": "Add breakfast from 7:30 AM to 8 AM"})
    assert r_bf.json()["pending_confirmation"]["type"] == "UPSERT_COMMITMENT"
    client.post("/api/v1/chat/messages", headers=hdr, json={"message": "yes"})
    avail_after = client.get("/api/v1/availability", headers=hdr).json()
    assert any(c["title"] == "breakfast" for c in avail_after["fixed_commitments"])

    # Remove evening break via TARS
    r_rm = client.post("/api/v1/chat/messages", headers=hdr, json={"message": "Remove evening break"})
    assert r_rm.json()["pending_confirmation"]["type"] == "REMOVE_COMMITMENT"
    client.post("/api/v1/chat/messages", headers=hdr, json={"message": "confirm"})
    avail_after2 = client.get("/api/v1/availability", headers=hdr).json()
    assert not any(c["title"].lower() == "evening break" for c in avail_after2["fixed_commitments"])
    assert any(c["title"].lower() == "breakfast" for c in avail_after2["fixed_commitments"])

    # Move / slot mini project to 4 PM directly onto timetable
    r_slot = client.post("/api/v1/chat/messages", headers=hdr, json={"message": "Move mini project to 4 PM"})
    assert r_slot.json()["pending_confirmation"]["type"] == "SLOT_TASK_SESSION"
    r_ok = client.post("/api/v1/chat/messages", headers=hdr, json={"message": "go ahead"})
    assert r_ok.status_code == 200
    sched_today = client.get("/api/v1/schedule/daily", headers=hdr, params={"date": today}).json()
    assert any(s["task_name"] == "mini project" and s["source"] == "manual" for s in sched_today["sessions"])


def test_sqlite_task_and_profile_persistence_across_reopen(tmp_path):
    from app.core.db import SQLiteStore

    db_file = str(tmp_path / "persist.db")
    store1 = SQLiteStore(db_file)
    user = store1.create_local_user("persist@example.com", "Pass123!", full_name="Persist User")
    store1.create_task(
        user["id"],
        {
            "name": "Persistent Task",
            "description": "Must survive restart",
            "category": "Projects",
            "daily_hours": 1.5,
            "estimated_minutes": 90,
            "remaining_minutes": 90,
            "start_date": date.today().isoformat(),
            "deadline": (date.today() + timedelta(days=1)).isoformat(),
            "priority": 4,
        },
    )
    store1.close()

    store2 = SQLiteStore(db_file)
    tasks = store2.list_tasks(user["id"])
    assert len(tasks) == 1
    assert tasks[0]["name"] == "Persistent Task"
    store2.close()


def test_transcribe_tts_and_rag_endpoints(client, monkeypatch):
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": "voice@example.com", "password": "Password123!", "full_name": "Voice User"},
    )
    hdr = {"Authorization": f"Bearer {resp.json()['access_token']}"}
    assert client.post("/api/v1/chat/transcribe", files={"file": ("a.wav", b"1234", "audio/wav")}).status_code == 401
    assert client.post("/api/v1/chat/tts", json={"text": "Hello"}).status_code == 401

    import app.api.v1.chat_notifications as chat_api

    monkeypatch.setattr(
        chat_api,
        "transcribe_audio_bytes",
        lambda audio_bytes, filename="speech.webm", language="en", default_language="en", settings=None: {
            "text": "Hey TARS show my weekly progress",
            "language": "en",
            "raw_language": "en",
            "duration": 1.4,
            "engine": "faster-whisper",
            "model": "small.en",
        },
    )
    monkeypatch.setattr(chat_api, "synthesize_speech_bytes", lambda text, voice=None, rate=None, settings=None: b"ID3fake-mp3")

    tx = client.post("/api/v1/chat/transcribe", headers=hdr, files={"file": ("speech.webm", b"fake", "audio/webm")})
    assert tx.status_code == 200 and tx.json()["model"] == "small.en"

    tts = client.post("/api/v1/chat/tts", headers=hdr, json={"text": "Hey there, ready to roll!"})
    assert tts.status_code == 200 and tts.headers["content-type"].startswith("audio/mpeg")

    hist = client.get("/api/v1/chat/messages", headers=hdr).json()
    assert hist["assistant_name"] == "TARS"
    assert hist["tts_available"] is True

    # RAG endpoint check
    rag = client.get("/api/v1/chat/rag/index", headers=hdr, params={"q": "sleep time"})
    assert rag.status_code == 200
    assert any(s["id"] == "routine:sleep_wake" for s in rag.json()["sources"][:3])

    # Clear chat history endpoint (no storage bloat across logins)
    client.post("/api/v1/chat/messages", headers=hdr, json={"message": "Hey TARS!"})
    assert len(client.get("/api/v1/chat/messages", headers=hdr).json()["messages"]) >= 2
    clr = client.delete("/api/v1/chat/messages", headers=hdr)
    assert clr.status_code == 200 and clr.json()["cleared"] is True and clr.json()["deleted_count"] >= 2
    assert client.get("/api/v1/chat/messages", headers=hdr).json()["messages"] == []


def test_decode_audio_to_float32_pyav_compat(tmp_path):
    import math
    import struct
    import wave

    from app.chatbot.speech_service import decode_audio_to_float32

    wav_file = tmp_path / "tone.wav"
    with wave.open(str(wav_file), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(
            b"".join(struct.pack("<h", int(4000 * math.sin(2 * math.pi * 440 * i / 16000))) for i in range(8000))
        )

    arr = decode_audio_to_float32(str(wav_file), target_rate=16000)
    assert arr.dtype.name == "float32"
    assert 7500 <= arr.size <= 8500
