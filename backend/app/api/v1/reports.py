from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.db import get_store
from app.core.tz import safe_zoneinfo
from app.services.report_service import get_category_report, get_daily_report, get_weekly_report

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/daily")
def daily_report(
    date_param: Optional[date] = Query(default=None, alias="date"),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    profile = store.get_profile(user.user_id)
    tz = safe_zoneinfo(profile.get("timezone"))
    target = date_param or datetime.now(timezone.utc).astimezone(tz).date()
    return get_daily_report(store, user.user_id, target)


@router.get("/weekly")
def weekly_report(
    week_start: Optional[date] = Query(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    profile = store.get_profile(user.user_id)
    tz = safe_zoneinfo(profile.get("timezone"))
    target = week_start or datetime.now(timezone.utc).astimezone(tz).date()
    return get_weekly_report(store, user.user_id, target)


@router.get("/categories")
def category_report(
    from_date: Optional[date] = Query(default=None, alias="from"),
    to_date: Optional[date] = Query(default=None, alias="to"),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    profile = store.get_profile(user.user_id)
    tz = safe_zoneinfo(profile.get("timezone"))
    today = datetime.now(timezone.utc).astimezone(tz).date()
    start = from_date or (today - timedelta(days=30))
    end = to_date or (today + timedelta(days=30))
    return get_category_report(store, user.user_id, start, end)
