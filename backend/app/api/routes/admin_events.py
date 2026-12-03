"""Superuser-only read-only feeds: the audit trail and published outbox events."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlmodel import col, select

from app.api.deps import SessionDep, get_current_active_superuser
from app.audit.models import AuditLog
from app.audit.schemas import AuditLogPublic
from app.outbox.models import OutboxEvent
from app.outbox.schemas import OutboxEventPublic

router = APIRouter(
    prefix="/admin",
    tags=["admin-events"],
    dependencies=[Depends(get_current_active_superuser)],
)

SkipParam = Annotated[int, Query(ge=0, description="Rows to skip")]
LimitParam = Annotated[int, Query(ge=1, le=100, description="Rows to return")]


@router.get("/audit", response_model=list[AuditLogPublic])
def list_audit(
    *,
    session: SessionDep,
    entity: Annotated[str | None, Query(max_length=32)] = None,
    entity_id: uuid.UUID | None = None,
    action: Annotated[str | None, Query(max_length=64)] = None,
    skip: SkipParam = 0,
    limit: LimitParam = 20,
) -> Any:
    """Recorded actions, newest first."""
    statement = select(AuditLog)
    if entity is not None:
        statement = statement.where(col(AuditLog.entity) == entity)
    if entity_id is not None:
        statement = statement.where(col(AuditLog.entity_id) == entity_id)
    if action is not None:
        statement = statement.where(col(AuditLog.action) == action)
    rows = session.exec(
        statement.order_by(col(AuditLog.created_at).desc(), col(AuditLog.id).desc())
        .offset(skip)
        .limit(limit)
    ).all()
    return [AuditLogPublic.model_validate(row) for row in rows]


@router.get("/events", response_model=list[OutboxEventPublic])
def list_events(
    *,
    session: SessionDep,
    event_type: Annotated[str | None, Query(max_length=64)] = None,
    entity_id: uuid.UUID | None = None,
    skip: SkipParam = 0,
    limit: LimitParam = 20,
) -> Any:
    """Published events, newest first. The sequence is an ordering aid only."""
    statement = select(OutboxEvent)
    if event_type is not None:
        statement = statement.where(col(OutboxEvent.event_type) == event_type)
    if entity_id is not None:
        statement = statement.where(col(OutboxEvent.entity_id) == entity_id)
    rows = session.exec(
        statement.order_by(
            col(OutboxEvent.created_at).desc(), col(OutboxEvent.sequence).desc()
        )
        .offset(skip)
        .limit(limit)
    ).all()
    return [OutboxEventPublic.model_validate(row) for row in rows]
