from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.db import get_store
from app.core.tz import safe_zoneinfo
from app.models.schemas import ProposalDecisionRequest, ProposalGenerateRequest
from app.services.schedule_service import (
    _format_proposal_response,
    approve_proposal_for_user,
    build_proposal_for_user,
    get_daily_schedule,
    get_weekly_schedule,
    reject_proposal_for_user,
)

router = APIRouter(prefix="/schedule", tags=["schedule"])


@router.get("/daily")
def daily_schedule(
    date_param: Optional[date] = Query(default=None, alias="date"),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    profile = store.get_profile(user.user_id)
    tz = safe_zoneinfo(profile.get("timezone"))
    target = date_param or datetime.now(timezone.utc).astimezone(tz).date()
    return get_daily_schedule(store, user.user_id, target)


@router.get("/weekly")
def weekly_schedule(
    week_start: Optional[date] = Query(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    profile = store.get_profile(user.user_id)
    tz = safe_zoneinfo(profile.get("timezone"))
    target = week_start or datetime.now(timezone.utc).astimezone(tz).date()
    return get_weekly_schedule(store, user.user_id, target)


@router.post("/proposals", status_code=status.HTTP_201_CREATED)
def generate_proposal(
    payload: ProposalGenerateRequest = ProposalGenerateRequest(),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    return build_proposal_for_user(
        store,
        user.user_id,
        trigger_reason=payload.trigger_reason,
        horizon_days=payload.horizon_days,
    )


@router.get("/proposals/pending")
def get_pending_proposal(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    row = store.get_latest_pending_proposal(user.user_id)
    return {"proposal": _format_proposal_response(row) if row else None}


@router.get("/proposals/{proposal_id}")
def get_proposal(
    proposal_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    row = store.get_proposal(user.user_id, proposal_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule proposal not found.")
    return _format_proposal_response(row)


@router.post("/proposals/{proposal_id}/approve")
def approve_proposal(
    proposal_id: str,
    payload: ProposalDecisionRequest = ProposalDecisionRequest(),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    return approve_proposal_for_user(store, user.user_id, proposal_id)


@router.post("/proposals/{proposal_id}/reject")
def reject_proposal(
    proposal_id: str,
    payload: ProposalDecisionRequest = ProposalDecisionRequest(),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    return reject_proposal_for_user(store, user.user_id, proposal_id)
