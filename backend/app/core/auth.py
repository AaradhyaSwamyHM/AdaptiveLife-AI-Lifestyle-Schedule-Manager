from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx
import jwt
from cryptography.x509 import load_pem_x509_certificate
from fastapi import Depends, Header, HTTPException, status

from app.core.config import Settings, get_settings

_FIREBASE_CERTS_URL = "https://www.googleapis.com/robot/v1/metadata/x509/securetoken@system.gserviceaccount.com"
_FIREBASE_CERTS_LOCK = threading.Lock()
_FIREBASE_CERTS_CACHE: dict[str, str] = {}
_FIREBASE_CERTS_EXPIRES_AT: float = 0.0


def _get_firebase_certs(force_refresh: bool = False) -> dict[str, str]:
    global _FIREBASE_CERTS_CACHE, _FIREBASE_CERTS_EXPIRES_AT
    now = time.time()
    with _FIREBASE_CERTS_LOCK:
        if not force_refresh and _FIREBASE_CERTS_CACHE and now < _FIREBASE_CERTS_EXPIRES_AT:
            return _FIREBASE_CERTS_CACHE
        resp = httpx.get(_FIREBASE_CERTS_URL, timeout=8.0)
        resp.raise_for_status()
        certs = resp.json()
        max_age = 3600
        cc = resp.headers.get("cache-control", "")
        for part in cc.split(","):
            part = part.strip().lower()
            if part.startswith("max-age="):
                try:
                    max_age = max(60, int(part.split("=", 1)[1]))
                except ValueError:
                    pass
        _FIREBASE_CERTS_CACHE = certs
        _FIREBASE_CERTS_EXPIRES_AT = now + max_age
        return certs


def verify_firebase_id_token(token: str, project_id: str) -> AuthenticatedUser:
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Firebase token header.") from exc

    kid = header.get("kid")
    if header.get("alg") != "RS256" or not kid:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unsupported Firebase token format.")

    certs = _get_firebase_certs()
    cert_pem = certs.get(str(kid))
    if not cert_pem:
        certs = _get_firebase_certs(force_refresh=True)
        cert_pem = certs.get(str(kid))
    if not cert_pem:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Firebase signing key not found.")

    try:
        cert = load_pem_x509_certificate(cert_pem.encode("utf-8"))
        public_key = cert.public_key()
        payload = jwt.decode(
            token,
            public_key,  # type: ignore[arg-type]
            algorithms=["RS256"],
            audience=project_id,
            issuer=f"https://securetoken.google.com/{project_id}",
        )
        sub = payload.get("sub")
        if not sub:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Firebase token missing subject.")
        return AuthenticatedUser(
            user_id=str(sub),
            email=str(payload.get("email", "")),
            raw_token=token,
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired Firebase ID token.",
        ) from exc


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: str
    email: str = ""
    raw_token: str = ""


def create_local_access_token(user_id: str, email: str, settings: Settings | None = None) -> str:
    cfg = settings or get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "email": email,
        "role": "authenticated",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=7)).timestamp()),
    }
    return jwt.encode(payload, cfg.local_jwt_secret, algorithm="HS256")


def decode_token(token: str, settings: Settings) -> AuthenticatedUser:
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing authentication token.")

    # 1. Verify Firebase ID Token (RS256) when FIREBASE_PROJECT_ID is configured
    if settings.firebase_project_id:
        try:
            alg = jwt.get_unverified_header(token).get("alg")
        except jwt.PyJWTError:
            alg = None
        if alg == "RS256":
            return verify_firebase_id_token(token, settings.firebase_project_id)

    # 2. Try Supabase JWT secret if configured
    if settings.supabase_jwt_secret:
        try:
            payload = jwt.decode(
                token,
                settings.supabase_jwt_secret,
                algorithms=["HS256"],
                options={"verify_aud": False},
            )
            sub = payload.get("sub")
            if sub:
                return AuthenticatedUser(user_id=str(sub), email=str(payload.get("email", "")), raw_token=token)
        except jwt.PyJWTError:
            if settings.database_mode == "supabase":
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid or expired authentication token.",
                )

    # 2. If Supabase URL + anon key are configured without JWT secret, verify via Supabase Auth /user
    if settings.database_mode == "supabase" and settings.supabase_url and settings.supabase_anon_key:
        try:
            resp = httpx.get(
                f"{settings.supabase_url}/auth/v1/user",
                headers={"Authorization": f"Bearer {token}", "apikey": settings.supabase_anon_key},
                timeout=8.0,
            )
            if resp.status_code == 200:
                user_json = resp.json()
                return AuthenticatedUser(
                    user_id=str(user_json["id"]),
                    email=str(user_json.get("email", "")),
                    raw_token=token,
                )
        except httpx.HTTPError:
            pass
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired Supabase token.",
        )

    # 3. Local dev HS256 verification
    try:
        payload = jwt.decode(token, settings.local_jwt_secret, algorithms=["HS256"])
        sub = payload.get("sub")
        if not sub:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token missing subject.")
        return AuthenticatedUser(user_id=str(sub), email=str(payload.get("email", "")), raw_token=token)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
        ) from exc


def get_current_user(
    authorization: Optional[str] = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization header.",
        )
    token = authorization.split(" ", 1)[1].strip()
    return decode_token(token, settings)
