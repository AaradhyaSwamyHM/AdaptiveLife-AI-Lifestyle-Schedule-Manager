from __future__ import annotations

import hashlib
import hmac
import secrets
import smtplib
import time
from email.message import EmailMessage

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.auth import AuthenticatedUser, create_local_access_token, get_current_user
from app.core.config import Settings, get_settings
from app.core.db import get_store
from app.core.logging_config import get_logger
from app.core.tz import safe_zoneinfo
from app.models.schemas import (
    AccountDeleteRequest,
    AuthLoginRequest,
    AuthOtpRequest,
    AuthOtpVerifyRequest,
    AuthRecoverRequest,
    AuthRegisterRequest,
    AvailabilityUpdateRequest,
    FeedbackCreateRequest,
    ProfileUpdateRequest,
    RegisterOtpVerifyRequest,
)
from app.scheduler.engine import compute_learning_stats

logger = get_logger(__name__)
router = APIRouter(tags=["auth-profile"])

_OTP_TTL_SECONDS = 600
_OTP_RESEND_COOLDOWN_SECONDS = 120
_OTP_MAX_ATTEMPTS = 5


def _hash_otp(email: str, otp: str, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), f"{email.lower()}:{otp}".encode("utf-8"), hashlib.sha256).hexdigest()


def _send_otp_email(settings: Settings, to_email: str, otp: str) -> bool:
    html_body = f"""
        <div style="font-family:Arial,sans-serif;max-width:460px;margin:0 auto;padding:24px;border:1px solid #e5e7eb;border-radius:12px;">
          <h2 style="margin:0 0 12px;color:#1e1b4b;">AdaptiveLife Login Code</h2>
          <p style="color:#4b5563;font-size:14px;">Enter this 6-digit OTP to sign in to your account:</p>
          <div style="font-size:32px;font-weight:800;letter-spacing:8px;padding:16px;background:#f5f3ff;color:#5b21b6;text-align:center;border-radius:10px;margin:16px 0;">
            {otp}
          </div>
          <p style="color:#6b7280;font-size:12px;">Expires in 10 minutes. Do not share this code with anyone.</p>
        </div>
        """
    text_body = (
        f"Your 6-digit AdaptiveLife login OTP is: {otp}\n\n"
        "This code expires in 10 minutes. If you did not request it, you can safely ignore this email."
    )

    # 1. Prefer Brevo HTTPS Email API (port 443, 300 free emails/day, sends to ANY Gmail with verified sender!)
    if settings.brevo_api_key and settings.brevo_from_email:
        import httpx

        resp = httpx.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={
                "api-key": settings.brevo_api_key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            json={
                "sender": {
                    "name": settings.brevo_from_name or "AdaptiveLife",
                    "email": settings.brevo_from_email,
                },
                "to": [{"email": to_email}],
                "subject": "AdaptiveLife — Your One-Time Login Code (OTP)",
                "textContent": text_body,
                "htmlContent": html_body,
            },
            timeout=12.0,
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Brevo API error ({resp.status_code}): {resp.text[:200]}")
        return True

    # 2. Fallback to Resend HTTPS Email API (port 443) — works on Render FREE tier
    if settings.resend_api_key:
        import httpx

        resp = httpx.post(
            "https://api.resend.com/emails",
            headers={
                "Authorization": f"Bearer {settings.resend_api_key}",
                "Content-Type": "application/json",
            },
            json={
                "from": settings.resend_from_email or "AdaptiveLife <onboarding@resend.dev>",
                "to": [to_email],
                "subject": "AdaptiveLife — Your One-Time Login Code (OTP)",
                "text": text_body,
                "html": html_body,
            },
            timeout=12.0,
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Resend API error ({resp.status_code}): {resp.text[:200]}")
        return True

    # 2. Fallback to Gmail SMTP (works locally, Docker Compose, VPS, and Render PAID plans)
    if not (settings.smtp_host and settings.smtp_user and settings.smtp_password):
        return False
    sender = settings.smtp_from_email or settings.smtp_user
    msg = EmailMessage()
    msg["Subject"] = "AdaptiveLife — Your One-Time Login Code (OTP)"
    msg["From"] = sender
    msg["To"] = to_email
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=12) as server:
        server.starttls()
        server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)
    return True


@router.get("/health")
def health_check(settings: Settings = Depends(get_settings)) -> dict[str, str]:
    return {
        "status": "ok",
        "database_mode": settings.database_mode,
        "version": "1.0.0",
    }


@router.get("/auth/mode")
def auth_mode(settings: Settings = Depends(get_settings)) -> dict[str, object]:
    mode = (
        "firebase"
        if settings.firebase_project_id
        else "supabase"
        if (settings.database_mode == "supabase" and settings.supabase_url)
        else "local"
    )
    return {
        "mode": mode,
        "firebase_configured": bool(settings.firebase_project_id),
        "firebase_project_id": settings.firebase_project_id or None,
        "supabase_configured": bool(settings.supabase_url and settings.supabase_anon_key),
    }


def _is_email_delivery_configured(settings: Settings) -> bool:
    return bool(
        (settings.brevo_api_key and settings.brevo_from_email)
        or settings.resend_api_key
        or (settings.smtp_host and settings.smtp_user and settings.smtp_password)
    )


@router.post("/auth/register/request-otp")
def request_register_otp(payload: AuthRegisterRequest, settings: Settings = Depends(get_settings)) -> dict[str, object]:
    """Step 1 of verified registration: prove the email/Gmail inbox exists by sending a 6-digit OTP."""
    store = get_store(settings)
    if store.get_local_user_by_email(payload.email):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists. Please sign in instead.",
        )

    otp_key = f"reg:{payload.email}"
    now = time.time()
    existing = store.get_password_otp(otp_key)
    if existing and now < float(existing["resend_after"]):
        retry_after = int(float(existing["resend_after"]) - now) + 1
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Please wait {retry_after} seconds before requesting a new verification code.",
        )

    otp = f"{secrets.randbelow(900000) + 100000:06d}"
    otp_hash = _hash_otp(otp_key, otp, settings.local_jwt_secret)
    store.save_password_otp(
        otp_key,
        otp_hash,
        expires_at=now + _OTP_TTL_SECONDS,
        resend_after=now + _OTP_RESEND_COOLDOWN_SECONDS,
    )

    sent = False
    try:
        sent = _send_otp_email(settings, payload.email, otp)
    except Exception as exc:
        logger.warning("Failed to send registration OTP email to %s: %s", payload.email, exc)
        store.delete_password_otp(otp_key)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to send verification code to that email. Please check the address and email settings.",
        ) from exc

    if sent:
        return {
            "sent": True,
            "email_configured": True,
            "resend_after_seconds": _OTP_RESEND_COOLDOWN_SECONDS,
            "expires_in_seconds": _OTP_TTL_SECONDS,
            "message": f"A 6-digit verification OTP has been sent to {payload.email}.",
        }

    logger.warning("Email delivery not configured — generated local dev REGISTER OTP for %s: %s", payload.email, otp)
    return {
        "sent": True,
        "email_configured": False,
        "resend_after_seconds": _OTP_RESEND_COOLDOWN_SECONDS,
        "expires_in_seconds": _OTP_TTL_SECONDS,
        "message": (
            "Email delivery is not configured yet (set BREVO_API_KEY + BREVO_FROM_EMAIL on Render, "
            "or SMTP_USER + SMTP_PASSWORD in .env). For local testing, check the backend server log for the 6-digit code."
        ),
    }


@router.post("/auth/register/verify-otp", status_code=status.HTTP_201_CREATED)
def verify_register_otp(payload: RegisterOtpVerifyRequest, settings: Settings = Depends(get_settings)) -> dict[str, object]:
    """Step 2 of verified registration: create the account ONLY after the 6-digit email OTP matches."""
    store = get_store(settings)
    otp_key = f"reg:{payload.email}"
    rec = store.get_password_otp(otp_key)
    if not rec:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No active verification OTP found. Please request a new code.",
        )

    now = time.time()
    if now > float(rec["expires_at"]):
        store.delete_password_otp(otp_key)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Verification OTP expired. Please request a new code.",
        )

    if int(rec["attempts"]) >= _OTP_MAX_ATTEMPTS:
        store.delete_password_otp(otp_key)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many incorrect attempts. Please request a new verification OTP.",
        )

    expected = str(rec["otp_hash"])
    candidate = _hash_otp(otp_key, payload.otp, settings.local_jwt_secret)
    if not hmac.compare_digest(expected, candidate):
        attempts = store.increment_otp_attempts(otp_key)
        left = max(0, _OTP_MAX_ATTEMPTS - attempts)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Incorrect verification code ({left} attempt(s) left).",
        )

    try:
        user = store.create_local_user(payload.email, payload.password, full_name=payload.full_name)
    except ValueError as exc:
        store.delete_password_otp(otp_key)
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    store.delete_password_otp(otp_key)
    token = create_local_access_token(user["id"], user["email"], settings)
    profile = store.get_profile(user["id"])
    return {"access_token": token, "token_type": "bearer", "user": user, "profile": profile}


@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register_local(payload: AuthRegisterRequest, settings: Settings = Depends(get_settings)) -> dict[str, object]:
    if _is_email_delivery_configured(settings):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email OTP verification is required to register. Please verify your Gmail address first.",
        )
    store = get_store(settings)
    try:
        user = store.create_local_user(payload.email, payload.password, full_name=payload.full_name)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    token = create_local_access_token(user["id"], user["email"], settings)
    profile = store.get_profile(user["id"])
    return {"access_token": token, "token_type": "bearer", "user": user, "profile": profile}


@router.post("/auth/login")
def login_local(payload: AuthLoginRequest, settings: Settings = Depends(get_settings)) -> dict[str, object]:
    store = get_store(settings)
    user = store.authenticate_local_user(payload.email, payload.password)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    token = create_local_access_token(user["id"], user["email"], settings)
    profile = store.get_profile(user["id"])
    return {"access_token": token, "token_type": "bearer", "user": user, "profile": profile}


@router.post("/auth/recover")
def recover_local(payload: AuthRecoverRequest, settings: Settings = Depends(get_settings)) -> dict[str, object]:
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail="Unverified password recovery is disabled. Please use 'Forgot password?' to sign in with Gmail OTP.",
    )


@router.post("/auth/otp/request")
def request_login_otp(payload: AuthOtpRequest, settings: Settings = Depends(get_settings)) -> dict[str, object]:
    store = get_store(settings)
    user = store.get_local_user_by_email(payload.email)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No account found for that email address.",
        )

    now = time.time()
    existing = store.get_password_otp(payload.email)
    if existing and now < float(existing["resend_after"]):
        retry_after = int(float(existing["resend_after"]) - now) + 1
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Please wait {retry_after} seconds before requesting a new OTP.",
        )

    otp = f"{secrets.randbelow(900000) + 100000:06d}"
    otp_hash = _hash_otp(payload.email, otp, settings.local_jwt_secret)
    store.save_password_otp(
        payload.email,
        otp_hash,
        expires_at=now + _OTP_TTL_SECONDS,
        resend_after=now + _OTP_RESEND_COOLDOWN_SECONDS,
    )

    smtp_sent = False
    try:
        smtp_sent = _send_otp_email(settings, payload.email, otp)
    except Exception as exc:
        logger.warning("Failed to send OTP email to %s: %s", payload.email, exc)
        store.delete_password_otp(payload.email)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to send OTP email right now. Check your Brevo / Resend / SMTP settings and try again.",
        ) from exc

    if smtp_sent:
        return {
            "sent": True,
            "email_configured": True,
            "resend_after_seconds": _OTP_RESEND_COOLDOWN_SECONDS,
            "expires_in_seconds": _OTP_TTL_SECONDS,
            "message": f"A 6-digit OTP has been sent to {payload.email}.",
        }

    # SMTP not configured yet — log OTP clearly for local dev so the user can test immediately
    logger.warning("SMTP not configured — generated local dev OTP for %s: %s", payload.email, otp)
    return {
        "sent": True,
        "email_configured": False,
        "resend_after_seconds": _OTP_RESEND_COOLDOWN_SECONDS,
        "expires_in_seconds": _OTP_TTL_SECONDS,
        "message": (
            "Email delivery (Gmail SMTP) is not configured yet. "
            "Configure SMTP_USER & SMTP_PASSWORD in .env to send OTPs to your Gmail inbox "
            "(for local testing, check the backend server log for the 6-digit code)."
        ),
    }


@router.post("/auth/otp/verify")
def verify_login_otp(payload: AuthOtpVerifyRequest, settings: Settings = Depends(get_settings)) -> dict[str, object]:
    store = get_store(settings)
    rec = store.get_password_otp(payload.email)
    if not rec:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No active OTP found. Please request a new code.",
        )

    now = time.time()
    remaining_wait = max(0, int(float(rec["resend_after"]) - now))
    if now > float(rec["expires_at"]):
        store.delete_password_otp(payload.email)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="OTP expired. Please request a new code.",
        )

    if int(rec["attempts"]) >= _OTP_MAX_ATTEMPTS:
        store.delete_password_otp(payload.email)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many incorrect attempts. Please request a new OTP.",
        )

    expected = str(rec["otp_hash"])
    candidate = _hash_otp(payload.email, payload.otp, settings.local_jwt_secret)
    if not hmac.compare_digest(expected, candidate):
        attempts = store.increment_otp_attempts(payload.email)
        left = max(0, _OTP_MAX_ATTEMPTS - attempts)
        wait_note = (
            f" You can resend a new code in {remaining_wait}s."
            if remaining_wait > 0
            else " You can resend a new code now."
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Incorrect OTP ({left} attempt(s) left).{wait_note}",
        )

    user = store.get_local_user_by_email(payload.email)
    store.delete_password_otp(payload.email)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found.")
    token = create_local_access_token(user["id"], user["email"], settings)
    profile = store.get_profile(user["id"])
    return {"access_token": token, "token_type": "bearer", "user": user, "profile": profile}


@router.get("/me")
def get_me(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    profile = store.get_profile(user.user_id)
    sessions = store.list_sessions(user.user_id)
    tasks = store.list_tasks(user.user_id)
    cat_map = {t["id"]: t["category"] for t in tasks}
    enriched = [{**s, "category": cat_map.get(s.get("task_id") or "", "Other")} for s in sessions]
    learning = compute_learning_stats(
        enriched,
        tz=safe_zoneinfo(profile.get("timezone")),
        learning_enabled=bool(profile.get("learning_enabled", True)),
        learning_reset_at=profile.get("learning_reset_at"),
    )
    return {**profile, "email": user.email, "learning_summary": learning}


@router.put("/me")
def update_me(
    payload: ProfileUpdateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    updates = payload.model_dump(exclude_none=True)
    if "notification_settings" in updates and hasattr(payload.notification_settings, "model_dump"):
        updates["notification_settings"] = payload.notification_settings.model_dump()  # type: ignore[union-attr]
    if "min_session_minutes" in updates or "max_session_minutes" in updates:
        cur = store.get_profile(user.user_id)
        min_m = updates.get("min_session_minutes", cur["min_session_minutes"])
        max_m = updates.get("max_session_minutes", cur["max_session_minutes"])
        if max_m < min_m:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="max_session_minutes must be greater than or equal to min_session_minutes.",
            )
    updated = store.update_profile(user.user_id, updates)
    return {**updated, "email": user.email}


@router.post("/learning/reset")
def reset_learning(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    from datetime import datetime, timezone

    store = get_store(settings)
    now_iso = datetime.now(timezone.utc).isoformat()
    updated = store.update_profile(user.user_id, {"learning_reset_at": now_iso})
    return {"reset": True, "learning_reset_at": updated.get("learning_reset_at")}


@router.get("/availability")
def get_availability(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    return store.get_availability(user.user_id)


@router.put("/availability")
def put_availability(
    payload: AvailabilityUpdateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    windows = [w.model_dump() for w in payload.windows]
    commitments = [c.model_dump() for c in payload.fixed_commitments]
    return store.replace_availability(user.user_id, windows, commitments)


@router.post("/feedback", status_code=status.HTTP_201_CREATED)
def submit_feedback(
    payload: FeedbackCreateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    return store.create_feedback(user.user_id, payload.model_dump())


@router.get("/feedback")
def list_feedback(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    return {"items": store.list_feedback(user.user_id)}


@router.get("/export")
def export_data(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    return store.export_user_data(user.user_id)


@router.delete("/account")
def delete_account(
    payload: AccountDeleteRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    if user.email and store.get_local_user_by_email(user.email):
        if not payload.password:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Please enter your password to delete your account.",
            )
        if not store.authenticate_local_user(user.email, payload.password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Incorrect password. Account was not deleted.",
            )
    store.delete_user_account(user.user_id)
    return {"deleted": True, "user_id": user.user_id}
