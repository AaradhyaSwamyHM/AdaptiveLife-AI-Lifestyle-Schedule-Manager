from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.db import get_store
from app.models.schemas import TaskActionRequest, TaskCreateRequest, TaskUpdateRequest
from app.services.task_service import (
    create_task_with_proposal,
    delete_task_with_proposal,
    perform_task_action,
    update_task_with_proposal,
)

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("")
def list_tasks(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    category: Optional[str] = Query(default=None),
    from_date: Optional[str] = Query(default=None, alias="from"),
    to_date: Optional[str] = Query(default=None, alias="to"),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    tasks = store.list_tasks(
        user.user_id,
        status=status_filter,
        category=category,
        from_date=from_date,
        to_date=to_date,
    )
    return {"items": tasks, "count": len(tasks)}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_task(
    payload: TaskCreateRequest,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    if idempotency_key:
        cached = store.get_idempotency(user.user_id, f"task_create:{idempotency_key}")
        if cached:
            return cached
    res = create_task_with_proposal(store, user.user_id, payload)
    if idempotency_key:
        store.save_idempotency(user.user_id, f"task_create:{idempotency_key}", res)
    return res


@router.get("/{task_id}")
def get_task_detail(
    task_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    from app.services.task_service import sync_task_timer_state
    task = sync_task_timer_state(store, user.user_id, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")
    events = store.list_task_events(user.user_id, task_id=task_id)
    sessions = [s for s in store.list_sessions(user.user_id) if s.get("task_id") == task_id]
    feedback = [f for f in store.list_feedback(user.user_id) if f.get("task_id") == task_id]
    suggestions: list[str] = []
    if task["status"] == "delayed":
        suggestions.append("Break remaining effort into smaller 25-45 minute blocks or shift lower-priority items.")
    elif task["remaining_minutes"] > 0:
        suggestions.append(f"Estimated {task['remaining_minutes']} minutes remaining across scheduled blocks.")
    else:
        suggestions.append("Task completed! Great consistency.")
    return {
        "task": task,
        "events": events,
        "sessions": sessions,
        "feedback": feedback,
        "suggestions": suggestions,
    }


@router.patch("/{task_id}")
def update_task(
    task_id: str,
    payload: TaskUpdateRequest,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    if idempotency_key:
        cached = store.get_idempotency(user.user_id, f"task_patch:{task_id}:{idempotency_key}")
        if cached:
            return cached
    res = update_task_with_proposal(store, user.user_id, task_id, payload)
    if idempotency_key:
        store.save_idempotency(user.user_id, f"task_patch:{task_id}:{idempotency_key}", res)
    return res


@router.delete("/{task_id}")
def delete_task(
    task_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    return delete_task_with_proposal(store, user.user_id, task_id)


@router.post("/{task_id}/actions")
def task_action(
    task_id: str,
    payload: TaskActionRequest,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    store = get_store(settings)
    if idempotency_key:
        cached = store.get_idempotency(user.user_id, f"task_action:{task_id}:{idempotency_key}")
        if cached:
            return cached
    res = perform_task_action(store, user.user_id, task_id, payload)
    if idempotency_key:
        store.save_idempotency(user.user_id, f"task_action:{task_id}:{idempotency_key}", res)
    return res
