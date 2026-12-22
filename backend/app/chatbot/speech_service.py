"""
English-only local Voice Assistant engine for TARS:
  - STT: faster-whisper `small.en` (cached on P:\\ai_cache\\faster-whisper\\small-en — 4x faster,
         sharper on Indian/US/UK/AU English accents, contractions & slang, zero foreign-script errors!)
  - Optional free-tier Groq cloud Whisper STT when GROQ_API_KEY is set.
  - TTS: edge-tts free Microsoft Neural English voices (e.g. en-US-GuyNeural, en-IN-NeerjaNeural)
         returning crisp MP3 bytes for TARS to speak replies back naturally!
"""
from __future__ import annotations

import asyncio
import os
import re
import tempfile
import threading
from pathlib import Path
from typing import Any

import numpy as np

from app.core.config import Settings, get_settings
from app.core.logging_config import get_logger

logger = get_logger(__name__)

_MODEL_LOCK = threading.Lock()
_MODEL_INSTANCE: Any = None
_MODEL_NAME_LOADED: str | None = None

_LOCAL_BASE_EN_DIR = Path(r"P:\ai_cache\faster-whisper\base-en")
_LOCAL_SMALL_EN_DIR = Path(r"P:\ai_cache\faster-whisper\small-en")
_ENGLISH_PROMPT = (
    "TARS, weekly progress, timetable, reschedule, sleep time, wake time, "
    "breakfast, lunch, dinner, evening break, college, mini project, add task, "
    "modify task, update task, rename, delete task, remove, priority, high, urgent, low, "
    "deadline, progress, percent, hours, minutes, tomorrow, today, Friday, "
    "mark complete, delay, approve proposal, productivity summary."
)
_CHAR_RUN_RE = re.compile(r"(.{1,4}?)\1{4,}")

ALLOWED_TTS_VOICES = {
    "en-US-GuyNeural": "Guy (US, Natural)",
    "en-US-AriaNeural": "Aria (US, Warm)",
    "en-IN-NeerjaNeural": "Neerja (India, Clear)",
    "en-IN-PrabhatNeural": "Prabhat (India, Crisp)",
    "en-GB-RyanNeural": "Ryan (UK, Classic)",
    "en-AU-WilliamNeural": "William (AU, Friendly)",
}


def is_whisper_available() -> bool:
    try:
        import faster_whisper  # noqa: F401

        return True
    except ImportError:
        return False


def is_tts_available() -> bool:
    try:
        import edge_tts  # noqa: F401

        return True
    except ImportError:
        return False


def get_loaded_whisper_model_name(settings: Settings | None = None) -> str:
    if _MODEL_NAME_LOADED:
        return _MODEL_NAME_LOADED
    cfg = settings or get_settings()
    return getattr(cfg, "whisper_model", "small.en") or "small.en"


def _get_safe_temp_dir() -> str | None:
    p_tmp = Path(r"P:\ai_cache\tmp")
    if Path("P:\\").exists():
        try:
            p_tmp.mkdir(parents=True, exist_ok=True)
            return str(p_tmp)
        except OSError:
            pass
    return None


def _is_hallucinated_repetition(text: str) -> bool:
    cleaned = text.strip()
    if not cleaned:
        return False
    if _CHAR_RUN_RE.search(cleaned):
        return True
    words = cleaned.split()
    if len(words) >= 6 and (len({w.lower() for w in words}) / len(words)) < 0.35:
        return True
    return False


def _normalize_audio(pcm_float32: np.ndarray) -> np.ndarray:
    """Remove DC offset and gently normalize quiet laptop mic recordings for crisp English WER."""
    if pcm_float32.size == 0:
        return pcm_float32
    centered = pcm_float32 - float(np.mean(pcm_float32))
    peak = float(np.max(np.abs(centered)))
    if peak < 1e-4:
        return np.zeros_like(centered)
    rms = float(np.sqrt(np.mean(centered * centered)))
    gain = min(8.0, 0.10 / max(rms, 1e-4))
    normalized = centered * gain
    max_after = float(np.max(np.abs(normalized)))
    if max_after > 0.95:
        normalized = normalized * (0.95 / max_after)
    return normalized.astype(np.float32)


def _trim_silence(pcm_float32: np.ndarray, sample_rate: int = 16000, pad_ms: int = 300) -> np.ndarray:
    """Fast NumPy RMS trim to drop long leading/trailing dead air without clipping soft consonants."""
    if pcm_float32.size < sample_rate // 2:
        return pcm_float32
    frame_size = max(1, sample_rate // 50)  # 20ms frames
    n_frames = pcm_float32.size // frame_size
    if n_frames <= 4:
        return pcm_float32
    framed = pcm_float32[: n_frames * frame_size].reshape(n_frames, frame_size)
    rms = np.sqrt(np.mean(framed * framed, axis=1))
    peak_rms = float(np.max(rms))
    if peak_rms < 1e-3:
        return np.zeros(0, dtype=np.float32)
    thresh = max(0.004, peak_rms * 0.025)
    active = np.flatnonzero(rms >= thresh)
    if active.size == 0:
        return pcm_float32
    pad_samples = int(sample_rate * pad_ms / 1000)
    start = max(0, int(active[0]) * frame_size - pad_samples)
    end = min(pcm_float32.size, (int(active[-1]) + 1) * frame_size + pad_samples)
    return pcm_float32[start:end]


def decode_audio_to_float32(input_path: str, target_rate: int = 16000) -> np.ndarray:
    """Decode any browser audio container (webm/opus, ogg, mp4, wav, mp3) to mono 16 kHz float32 PCM."""
    import av

    resampler = av.AudioResampler(format="s16", layout="mono", rate=target_rate)
    chunks: list[np.ndarray] = []

    with av.open(input_path, mode="r") as container:
        audio_streams = [s for s in container.streams if s.type == "audio"]
        if not audio_streams:
            raise ValueError("Uploaded file contains no audio stream.")
        for frame in container.decode(audio_streams[0]):
            resampled_frames = resampler.resample(frame)
            if resampled_frames:
                for rframe in resampled_frames:
                    chunks.append(rframe.to_ndarray().reshape(-1))
        flushed = resampler.resample(None)
        if flushed:
            for rframe in flushed:
                chunks.append(rframe.to_ndarray().reshape(-1))

    if not chunks:
        return np.zeros(0, dtype=np.float32)

    pcm_int16 = np.concatenate(chunks)
    pcm_f32 = (pcm_int16.astype(np.float32) / 32768.0).clip(-1.0, 1.0)
    return _normalize_audio(pcm_f32)


def _resolve_model_candidates(cfg: Settings) -> list[tuple[str, str]]:
    candidates: list[tuple[str, str]] = []
    cache_dir = (getattr(cfg, "whisper_cache_dir", "") or "").strip()
    configured = (getattr(cfg, "whisper_model", "") or "small.en").strip()

    def _add(ref: str, label: str) -> None:
        if all(r != ref for r, _ in candidates):
            candidates.append((ref, label))

    base_en_dir = Path(cache_dir) / "base-en" if cache_dir else _LOCAL_BASE_EN_DIR
    small_en_dir = Path(cache_dir) / "small-en" if cache_dir else _LOCAL_SMALL_EN_DIR
    if configured in ("small.en", "Systran/faster-whisper-small.en") and small_en_dir.is_dir() and (small_en_dir / "model.bin").exists():
        _add(str(small_en_dir), "small.en")
    elif configured in ("base.en", "Systran/faster-whisper-base.en") and base_en_dir.is_dir() and (base_en_dir / "model.bin").exists():
        _add(str(base_en_dir), "base.en")
    elif Path(configured).is_dir() and (Path(configured) / "model.bin").exists():
        _add(configured, Path(configured).name)
    elif configured:
        _add(configured, configured)

    if _LOCAL_SMALL_EN_DIR.is_dir() and (_LOCAL_SMALL_EN_DIR / "model.bin").exists():
        _add(str(_LOCAL_SMALL_EN_DIR), "small.en")
    if _LOCAL_BASE_EN_DIR.is_dir() and (_LOCAL_BASE_EN_DIR / "model.bin").exists():
        _add(str(_LOCAL_BASE_EN_DIR), "base.en")
    _add("small.en", "small.en")
    _add("base.en", "base.en")
    return candidates


def _get_model(settings: Settings | None = None) -> tuple[Any, str]:
    global _MODEL_INSTANCE, _MODEL_NAME_LOADED
    cfg = settings or get_settings()
    candidates = _resolve_model_candidates(cfg)
    labels = {lbl for _, lbl in candidates}

    with _MODEL_LOCK:
        if _MODEL_INSTANCE is not None and _MODEL_NAME_LOADED in labels:
            return _MODEL_INSTANCE, str(_MODEL_NAME_LOADED)
        from faster_whisper import WhisperModel

        last_err: Exception | None = None
        for model_ref, label in candidates:
            try:
                logger.info("Loading English Whisper model '%s' from '%s' (cpu/int8, 4 threads)...", label, model_ref)
                _MODEL_INSTANCE = WhisperModel(model_ref, device="cpu", compute_type="int8", cpu_threads=4)
                _MODEL_NAME_LOADED = label
                logger.info("Loaded Whisper model '%s'.", label)
                return _MODEL_INSTANCE, label
            except Exception as exc:
                last_err = exc
                logger.warning("Failed to load Whisper model '%s': %s", label, exc)
        raise RuntimeError(f"Unable to load any local Whisper model: {last_err}")


def warmup_whisper_async(settings: Settings | None = None) -> None:
    if not is_whisper_available():
        return
    cfg = settings or get_settings()

    def _run() -> None:
        try:
            _get_model(cfg)
        except Exception:
            logger.debug("Skipping Whisper warmup.", exc_info=True)

    threading.Thread(target=_run, name="whisper-warmup", daemon=True).start()


def transcribe_audio_bytes(
    audio_bytes: bytes,
    *,
    filename: str = "speech.webm",
    language: str | None = "en",
    default_language: str | None = "en",
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Fast, English-only speech transcription for all global English accents & slang."""
    if not audio_bytes:
        raise ValueError("Empty audio recording received.")

    cfg = settings or get_settings()

    # Prefer free-tier Groq cloud Whisper (sub-second, works even on lean 512 MB cloud containers!)
    groq_key = (getattr(cfg, "groq_api_key", "") or "").strip()
    if groq_key:
        try:
            import httpx

            groq_model = (getattr(cfg, "groq_stt_model", "") or "whisper-large-v3-turbo").strip()
            with httpx.Client(timeout=20.0) as client:
                r = client.post(
                    "https://api.groq.com/openai/v1/audio/transcriptions",
                    headers={"Authorization": f"Bearer {groq_key}"},
                    files={"file": (filename, audio_bytes)},
                    data={
                        "model": groq_model,
                        "language": "en",
                        "prompt": _ENGLISH_PROMPT,
                        "response_format": "verbose_json",
                    },
                )
            if r.status_code == 200:
                payload = r.json()
                txt = str(payload.get("text", "")).strip()
                if txt:
                    return {
                        "text": txt,
                        "language": "en",
                        "raw_language": "en",
                        "duration": round(float(payload.get("duration") or 0.0), 2),
                        "engine": "groq",
                        "model": groq_model,
                    }
        except Exception as exc:
            logger.warning("Groq STT unavailable (%s); falling back to local Whisper.", exc)

    if not is_whisper_available():
        raise RuntimeError(
            "Speech-to-text requires either GROQ_API_KEY (recommended for cloud deploys) or local faster-whisper."
        )

    model, loaded_model_name = _get_model(cfg)
    suffix = Path(filename).suffix.lower()
    if suffix not in {".webm", ".wav", ".ogg", ".mp4", ".m4a", ".mp3", ".flac"}:
        suffix = ".webm"

    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False, dir=_get_safe_temp_dir()) as tmp:
            tmp.write(audio_bytes)
            tmp_path = tmp.name

        import time

        t0 = time.perf_counter()
        audio_np = _trim_silence(decode_audio_to_float32(tmp_path, target_rate=16000), target_rate := 16000)
        duration = round(float(audio_np.size) / float(target_rate), 2)
        if audio_np.size < 3200:
            return {
                "text": "",
                "language": "en",
                "raw_language": "en",
                "duration": duration,
                "engine": "faster-whisper",
                "model": loaded_model_name,
            }

        def _decode(use_prompt: bool) -> str:
            segments_iter, _info = model.transcribe(
                audio_np,
                language="en",
                task="transcribe",
                beam_size=2,
                best_of=2,
                temperature=0.0,
                repetition_penalty=1.10,
                no_repeat_ngram_size=3,
                compression_ratio_threshold=2.2,
                log_prob_threshold=-1.0,
                no_speech_threshold=0.55,
                condition_on_previous_text=False,
                vad_filter=False,
                initial_prompt=_ENGLISH_PROMPT if use_prompt else None,
            )
            segs = [
                s.text.strip()
                for s in segments_iter
                if s.text.strip()
                and not (getattr(s, "no_speech_prob", 0.0) > 0.65 and getattr(s, "avg_logprob", 0.0) < -0.75)
            ]
            return " ".join(segs).strip()

        text = _decode(use_prompt=True)
        if _is_hallucinated_repetition(text):
            retry = _decode(use_prompt=False)
            text = retry if (retry and not _is_hallucinated_repetition(retry)) else ""

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        logger.info("Transcribed %.2fs audio in %dms using '%s'.", duration, elapsed_ms, loaded_model_name)

        return {
            "text": text,
            "language": "en",
            "raw_language": "en",
            "duration": duration,
            "engine": "faster-whisper",
            "model": loaded_model_name,
        }
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def synthesize_speech_bytes(
    text: str,
    *,
    voice: str | None = None,
    rate: str | None = None,
    settings: Settings | None = None,
) -> bytes:
    """
    Synthesize natural English neural speech MP3 bytes using free `edge-tts`.
    Raises RuntimeError if edge-tts is unavailable or network fails (frontend falls back to browser TTS).
    """
    if not is_tts_available():
        raise RuntimeError("edge-tts package is not installed.")
    cleaned = re.sub(r"\s+", " ", text).strip()
    # Keep voice replies snappy and natural
    cleaned = re.sub(r"[*_`#]", "", cleaned)[:600]
    if not cleaned:
        raise ValueError("Nothing to speak.")

    cfg = settings or get_settings()
    chosen_voice = voice if voice in ALLOWED_TTS_VOICES else (getattr(cfg, "tts_voice", "") or "en-US-GuyNeural")
    if chosen_voice not in ALLOWED_TTS_VOICES:
        chosen_voice = "en-US-GuyNeural"
    safe_rate = rate if rate in {"-10%", "+4%", "+15%", "+28%"} else "+4%"

    async def _run() -> bytes:
        import edge_tts

        comm = edge_tts.Communicate(cleaned, voice=chosen_voice, rate=safe_rate)
        chunks: list[bytes] = []
        async for msg in comm.stream():
            if msg["type"] == "audio" and msg.get("data"):
                chunks.append(msg["data"])
        return b"".join(chunks)

    return asyncio.run(_run())
