"""
TARS LLM Client — English-only, fast, efficient, warm personality.
Prefers:
  1. Free Google Gemini API (`gemini-2.5-flash`) if GEMINI_API_KEY is configured (<1s, zero local load)
  2. Local Ollama `phi4-mini:latest` (2.5 GB, Microsoft's crisp, fast English model!)
  3. Local Ollama `qwen3.5:4b` as fallback
"""
from __future__ import annotations

import json
import re
import threading
import time
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.core.logging_config import get_logger

logger = get_logger(__name__)

# phi4-mini:latest is smaller (2.5 GB vs 3.3 GB), faster, and built sharply for English!
PREFERRED_MODELS = ("phi4-mini:latest", "llama3.2:3b", "qwen3.5:4b")

ALLOWED_INTENTS = {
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

VALID_CATEGORIES = {
    "Academics",
    "Personal Growth",
    "Technical Skills",
    "Health & Fitness",
    "Career Development",
    "Projects",
    "Hobbies & Interests",
    "Daily Routine",
    "Other",
}

_STATUS_CACHE_TTL_SEC = 15.0
_cache_lock = threading.Lock()
_status_cache: dict[str, Any] = {
    "ts": 0.0,
    "base_url": "",
    "available": False,
    "model": None,
    "models": [],
}

_http_client = httpx.Client(
    limits=httpx.Limits(max_keepalive_connections=4, max_connections=8),
)


def _normalize_base_url(base_url: str) -> str:
    url = base_url.rstrip("/")
    if url.startswith("http://localhost"):
        return url.replace("http://localhost", "http://127.0.0.1", 1)
    if url.startswith("https://localhost"):
        return url.replace("https://localhost", "https://127.0.0.1", 1)
    return url


def _is_qwen3_family(model_name: str) -> bool:
    return "qwen3" in model_name.lower()


def _strip_think_blocks(text: str) -> str:
    return re.sub(r"<think>[\s\S]*?</think>", "", text, flags=re.IGNORECASE).strip()


def resolve_active_model(installed_models: list[str], configured_model: str) -> str | None:
    if not installed_models:
        return configured_model or None
    candidates: list[str] = []
    if configured_model:
        candidates.append(configured_model)
    for m in PREFERRED_MODELS:
        if m not in candidates:
            candidates.append(m)

    for cand in candidates:
        if cand in installed_models:
            return cand
        base = cand.split(":", 1)[0]
        for inst in installed_models:
            if inst.split(":", 1)[0] == base:
                return inst
    return installed_models[0]


def get_ollama_status(settings: Settings | None = None, *, force_refresh: bool = False) -> dict[str, Any]:
    cfg = settings or get_settings()
    if getattr(cfg, "gemini_api_key", "").strip():
        g_model = getattr(cfg, "gemini_model", "gemini-2.5-flash") or "gemini-2.5-flash"
        return {"available": True, "model": g_model, "models": [g_model], "provider": "gemini"}
    base_url = _normalize_base_url(cfg.ollama_base_url)
    now = time.monotonic()

    with _cache_lock:
        if (
            not force_refresh
            and _status_cache["base_url"] == base_url
            and (now - _status_cache["ts"]) < _STATUS_CACHE_TTL_SEC
        ):
            return {
                "available": _status_cache["available"],
                "model": _status_cache["model"],
                "models": list(_status_cache["models"]),
            }

    available = False
    models: list[str] = []
    active_model: str | None = None
    try:
        resp = _http_client.get(f"{base_url}/api/tags", timeout=1.5)
        if resp.status_code == 200:
            available = True
            payload = resp.json()
            models = [str(m.get("name", "")) for m in payload.get("models", []) if m.get("name")]
            active_model = resolve_active_model(models, cfg.ollama_model)
    except httpx.HTTPError:
        available = False

    with _cache_lock:
        _status_cache["ts"] = now
        _status_cache["base_url"] = base_url
        _status_cache["available"] = available
        _status_cache["model"] = active_model
        _status_cache["models"] = list(models)

    return {"available": available, "model": active_model, "models": models}


def check_ollama_available(settings: Settings | None = None) -> bool:
    return bool(get_ollama_status(settings)["available"])


def _build_chat_payload(
    *,
    model: str,
    messages: list[dict[str, str]],
    temperature: float,
    num_predict: int,
    json_mode: bool = False,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": model,
        "stream": False,
        "keep_alive": "15m",
        "messages": messages,
        "options": {
            "temperature": temperature,
            "num_predict": num_predict,
        },
    }
    if _is_qwen3_family(model):
        body["think"] = False
    if json_mode:
        body["format"] = "json"
    return body


def _gemini_generate(
    cfg: Settings,
    *,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.25,
    max_tokens: int = 240,
    json_mode: bool = False,
) -> str | None:
    api_key = (getattr(cfg, "gemini_api_key", "") or "").strip()
    if not api_key:
        return None
    model = (getattr(cfg, "gemini_model", "") or "gemini-2.5-flash").strip()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    gen_cfg: dict[str, Any] = {"temperature": temperature, "maxOutputTokens": max_tokens}
    if json_mode:
        gen_cfg["responseMimeType"] = "application/json"
    body: dict[str, Any] = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": gen_cfg,
    }
    try:
        resp = _http_client.post(url, params={"key": api_key}, json=body, timeout=15.0)
        if resp.status_code != 200:
            return None
        payload = resp.json()
        cands = payload.get("candidates") or []
        if not cands:
            return None
        parts = ((cands[0].get("content") or {}).get("parts")) or []
        return "".join(str(p.get("text", "")) for p in parts).strip() or None
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return None


def warmup_ollama_async(settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    if getattr(cfg, "gemini_api_key", "").strip():
        return

    def _run() -> None:
        status = get_ollama_status(cfg, force_refresh=True)
        model = status.get("model")
        if not status.get("available") or not model:
            return
        base_url = _normalize_base_url(cfg.ollama_base_url)
        try:
            body = _build_chat_payload(
                model=model,
                messages=[{"role": "user", "content": "hi"}],
                temperature=0.0,
                num_predict=1,
            )
            _http_client.post(f"{base_url}/api/chat", json=body, timeout=45.0)
            logger.info("Warmed up local TARS model '%s'", model)
        except httpx.HTTPError:
            logger.debug("Skipping Ollama warmup (service unavailable or busy).")

    threading.Thread(target=_run, name="ollama-warmup", daemon=True).start()


def extract_nlu_with_llm(
    *,
    user_message: str,
    existing_task_names: list[str],
    commitment_names: list[str] | None = None,
    preferred_language: str | None = "en",
    today_iso: str,
    recent_history: list[dict[str, str]] | None = None,
    settings: Settings | None = None,
) -> dict[str, Any] | None:
    cfg = settings or get_settings()
    status = get_ollama_status(cfg)
    model = status.get("model")
    if not status.get("available") or not model:
        return None

    base_url = _normalize_base_url(cfg.ollama_base_url)
    task_list_str = ", ".join(existing_task_names[:20]) if existing_task_names else "(none)"
    comm_list_str = ", ".join((commitment_names or [])[:15]) if commitment_names else "(none)"

    system_prompt = (
        "You are TARS's precision English NLU parser for a productivity, routine, and timetable app. "
        "Understand ALL English accents (Indian, US, UK, AU), grammar variations, contractions, slang "
        "('gonna', 'wanna', 'bump', 'knocked out', 'slot in', 'cheers'), and ASR typos ('launch'=lunch, 'shedule'=schedule).\n"
        f"Today: {today_iso}. Active tasks: [{task_list_str}]. Daily commitments: [{comm_list_str}].\n"
        "Allowed intents: GREETING, GRATITUDE, FAREWELL, SMALL_TALK, SHOW_DAILY_ROUTINE, SHOW_TODAY_SCHEDULE, "
        "SHOW_WEEKLY_PROGRESS, PRODUCTIVITY_SUMMARY, UPDATE_SCHEDULE, RESCHEDULE_TASK, MODIFY_TIMETABLE, "
        "ADD_TASK, MODIFY_TASK, DELETE_TASK, MARK_COMPLETE, DELAY_TASK, HELP_FALLBACK.\n"
        "Use MODIFY_TASK when user edits a task's name, priority, deadline, daily hours/duration, category, progress %, or status. "
        "Use DELETE_TASK when user wants to delete/remove an existing task.\n"
        "Return ONLY JSON:\n"
        '{"intent":"<INTENT>","confidence":0.0,"task_name":null,"matched_task":null,'
        '"daily_hours":null,"target_date":null,"delay_minutes":null,"category":null,"priority":null}'
    )

    raw: str | None = None
    if status.get("provider") == "gemini":
        raw = _gemini_generate(cfg, system_prompt=system_prompt, user_prompt=user_message, temperature=0.0, max_tokens=160, json_mode=True)
        if raw is None:
            return None

    try:
        if raw is None:
            body = _build_chat_payload(
                model=model,
                messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_message}],
                temperature=0.0,
                num_predict=140,
                json_mode=True,
            )
            resp = _http_client.post(f"{base_url}/api/chat", json=body, timeout=12.0)
            if resp.status_code != 200:
                return None
            raw = _strip_think_blocks((resp.json().get("message") or {}).get("content", ""))
        if not raw:
            return None
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            return None
        intent = str(parsed.get("intent", "")).strip().upper()
        if intent not in ALLOWED_INTENTS:
            return None
        cat = parsed.get("category") if parsed.get("category") in VALID_CATEGORIES else None
        return {
            "intent": intent,
            "language": "en",
            "confidence": float(parsed.get("confidence") or 0.8),
            "task_name": str(parsed["task_name"]).strip()[:100] if parsed.get("task_name") else None,
            "matched_task": str(parsed["matched_task"]).strip() if parsed.get("matched_task") else None,
            "daily_hours": float(parsed["daily_hours"]) if isinstance(parsed.get("daily_hours"), (int, float)) else None,
            "target_date": str(parsed["target_date"]).strip() if parsed.get("target_date") else None,
            "delay_minutes": int(parsed["delay_minutes"]) if isinstance(parsed.get("delay_minutes"), (int, float)) else None,
            "category": cat,
            "priority": int(parsed["priority"]) if isinstance(parsed.get("priority"), (int, float)) else None,
            "model": model,
        }
    except (httpx.HTTPError, ValueError, TypeError):
        return None


def generate_grounded_reply(
    *,
    user_message: str,
    language: str = "en",
    intent: str,
    grounded_facts: str,
    recent_history: list[dict[str, str]] | None = None,
    style: str | None = None,
    humor_level: int | None = None,
    custom_instructions: str | None = None,
    settings: Settings | None = None,
) -> str | None:
    """Ask Gemini free tier or local Ollama (phi4-mini) to craft a warm, witty, concise TARS reply in English."""
    cfg = settings or get_settings()
    status = get_ollama_status(cfg)
    model = status.get("model")
    if not status.get("available") or not model:
        return None

    style_line = {
        "concise": "Keep replies ultra-brief (1 crisp sentence, direct facts only).",
        "friendly": "Be extra warm, upbeat, and encouraging.",
        "coach": "Act like an energetic productivity coach — motivate and suggest one concrete next action.",
    }.get(style or "balanced", "Keep replies balanced, natural, and conversational (1–3 short sentences).")
    humor_val = 75 if humor_level is None else max(0, min(100, int(humor_level)))
    humor_line = (
        "Keep tone completely serious and zero jokes."
        if humor_val == 0
        else f"Light humor setting is {humor_val}%."
    )
    extra = f" User preference: {custom_instructions.strip()[:300]}" if custom_instructions and custom_instructions.strip() else ""

    base_url = _normalize_base_url(cfg.ollama_base_url)
    system_prompt = (
        "You are TARS — a warm, smart, voice-friendly personal assistant in the AdaptiveLife app "
        "(inspired by Interstellar's helpful TARS, never robotic!). "
        f"{style_line} {humor_line}{extra} "
        "Answer the user's ACTUAL message directly and thoughtfully. "
        "Do NOT answer random questions or unknown commands with a generic 'Good morning' greeting! "
        "If the user asks about their tasks, routine, schedule, or stats, use ONLY the grounded RAG facts below "
        "and NEVER invent times, tasks, or commitments. "
        "If the user asks a general question, chats casually, or seeks advice/ideas, respond naturally and helpfully "
        "using your general knowledge, keeping it short and conversational. "
        "Always address the user directly as 'you'/'your'. "
        "Treat obvious spelling typos sensibly ('launch' means 'lunch', 'mobies' means 'movies'). "
        "Never confuse today's date with another weekday, and never claim a pending proposal is already approved."
    )
    user_payload = f"Intent: {intent}\nUser said: {user_message}\nRAG facts:\n{grounded_facts}"

    if status.get("provider") == "gemini":
        return _gemini_generate(cfg, system_prompt=system_prompt, user_prompt=user_payload, temperature=0.35, max_tokens=200)

    msgs: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    if recent_history:
        for m in recent_history[-4:]:
            if m.get("role") in ("user", "assistant") and m.get("content"):
                msgs.append({"role": m["role"], "content": str(m["content"])[:180]})
    msgs.append({"role": "user", "content": user_payload})

    body = _build_chat_payload(
        model=model,
        messages=msgs,
        temperature=0.30,
        num_predict=240,
    )
    try:
        resp = _http_client.post(f"{base_url}/api/chat", json=body, timeout=12.0)
        if resp.status_code != 200:
            return None
        content = _strip_think_blocks((resp.json().get("message") or {}).get("content", ""))
        return content or None
    except httpx.HTTPError:
        return None
