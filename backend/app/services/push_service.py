from __future__ import annotations

import base64
import json
import threading
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid
from pywebpush import WebPushException, webpush

from app.core.config import BASE_DIR, Settings, get_settings
from app.core.db import SQLiteStore
from app.core.logging_config import get_logger

logger = get_logger(__name__)

_key_lock = threading.Lock()
_cached_keys: dict[str, tuple[str, str]] = {}


def _resolve_key_file(cfg: Settings) -> Path:
    """Persist auto-generated VAPID keys beside the SQLite DB so Docker/Render volumes preserve them."""
    try:
        sqlite_dir = Path(cfg.sqlite_path).resolve().parent
        return sqlite_dir / "vapid_keys.json"
    except Exception:
        return BASE_DIR / "data" / "vapid_keys.json"


def _generate_vapid_pair() -> tuple[str, str]:
    """Generate a URL-safe base64 uncompressed P-256 public key and PEM private key."""
    vapid = Vapid()
    vapid.generate_keys()
    raw_pub = vapid.public_key.public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.UncompressedPoint,
    )
    pub_b64 = base64.urlsafe_b64encode(raw_pub).rstrip(b"=").decode("ascii")
    priv_pem = vapid.private_pem().decode("utf-8")
    return pub_b64, priv_pem


def get_vapid_keys(settings: Settings | None = None) -> tuple[str, str]:
    """
    Return (public_key_b64, private_key_pem_or_b64).
    Uses VAPID_PUBLIC_KEY / VAPID_PRIVATE_KEY env vars if set; otherwise auto-generates
    and persists a stable keypair in backend/data/vapid_keys.json so device subscriptions
    survive server restarts.
    """
    global _cached_keys
    cfg = settings or get_settings()

    env_pub = (cfg.vapid_public_key or "").strip()
    env_priv = (cfg.vapid_private_key or "").strip()
    if env_pub and env_priv:
        return env_pub, env_priv.replace("\\n", "\n")

    key_file = _resolve_key_file(cfg)
    cache_key = str(key_file)

    with _key_lock:
        if cache_key in _cached_keys:
            return _cached_keys[cache_key]

        if key_file.exists():
            try:
                data = json.loads(key_file.read_text(encoding="utf-8"))
                pub = str(data.get("public_key") or "").strip()
                priv = str(data.get("private_key") or "").strip()
                if pub and priv:
                    _cached_keys[cache_key] = (pub, priv)
                    return _cached_keys[cache_key]
            except Exception:
                logger.warning("Failed to read persisted VAPID keys; regenerating.")

        pub, priv = _generate_vapid_pair()
        key_file.parent.mkdir(parents=True, exist_ok=True)
        key_file.write_text(
            json.dumps({"public_key": pub, "private_key": priv}, indent=2),
            encoding="utf-8",
        )
        _cached_keys[cache_key] = (pub, priv)
        logger.info("Generated and persisted new VAPID keypair at %s", key_file)
        return _cached_keys[cache_key]


def get_public_vapid_key(settings: Settings | None = None) -> str:
    pub, _ = get_vapid_keys(settings)
    return pub


def send_web_push(
    store: SQLiteStore,
    user_id: str,
    notification: dict[str, Any],
    settings: Settings | None = None,
) -> dict[str, Any]:
    """
    Deliver a real OS-level Web Push notification to every active subscribed device for user_id.
    Works even when the website or browser tab is completely closed.
    Automatically revokes stale (HTTP 404/410) device subscriptions.
    """
    cfg = settings or get_settings()
    subs = store.list_push_subscriptions_with_secrets(user_id)
    if not subs:
        return {"sent": 0, "failed": 0, "revoked": 0, "subscriptions": 0}

    profile = store.get_profile(user_id)
    notif_settings = profile.get("notification_settings") or {}
    if not notif_settings.get("enabled", True):
        return {"sent": 0, "failed": 0, "revoked": 0, "subscriptions": len(subs), "skipped": "disabled"}

    notif_type = str(notification.get("type") or "reminder")
    type_toggles = notif_settings.get("types") or {}
    if type_toggles.get(notif_type) is False:
        return {"sent": 0, "failed": 0, "revoked": 0, "subscriptions": len(subs), "skipped": "type_disabled"}
    task_id = notification.get("task_id")
    sound = bool(notif_settings.get("sound", True))
    vibrate = bool(notif_settings.get("vibration", True))
    is_urgent = notif_type in ("starting_now", "overdue_task", "deadline_approaching")
    require_interaction = bool(notif_settings.get("require_interaction", True)) and is_urgent

    payload = json.dumps(
        {
            "id": notification.get("id"),
            "task_id": task_id,
            "type": notif_type,
            "title": notification.get("title") or "AdaptiveLife Reminder",
            "body": notification.get("body") or "You have a scheduled update.",
            "tag": f"adaptivelife-{notification.get('id') or notif_type}",
            "url": f"/?task={task_id}" if task_id else "/",
            "sound": sound,
            "vibrate": vibrate,
            "requireInteraction": require_interaction,
            "timestamp": notification.get("scheduled_for"),
        }
    )

    _, priv_key = get_vapid_keys(cfg)
    vapid_claims = {"sub": (cfg.vapid_subject or "mailto:admin@example.com").strip()}

    sent = 0
    failed = 0
    revoked = 0

    for sub in subs:
        sub_info = {
            "endpoint": sub["endpoint"],
            "keys": {
                "p256dh": sub["p256dh"],
                "auth": sub["auth_secret"],
            },
        }
        try:
            webpush(
                subscription_info=sub_info,
                data=payload,
                vapid_private_key=priv_key,
                vapid_claims=vapid_claims,
                ttl=86400,
                headers={"Urgency": "high" if is_urgent else "normal"},
            )
            store.mark_push_subscription_success(sub["id"])
            sent += 1
        except WebPushException as exc:
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            if status_code in (404, 410):
                store.revoke_push_subscription(user_id, sub["id"])
                revoked += 1
                logger.info("Revoked expired push subscription %s (HTTP %s)", sub["id"], status_code)
            else:
                failed += 1
                logger.warning("Web push failed for sub %s (status=%s): %s", sub["id"], status_code, exc)
        except Exception as exc:
            failed += 1
            logger.warning("Unexpected web push error for sub %s: %s", sub["id"], exc)

    return {"sent": sent, "failed": failed, "revoked": revoked, "subscriptions": len(subs)}
