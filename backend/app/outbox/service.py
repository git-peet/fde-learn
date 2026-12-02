"""Recording outbox events inside a caller-owned transaction."""

import uuid
from typing import Any

from sqlmodel import Session

from app.outbox.events import EVENT_TYPES
from app.outbox.models import OutboxEvent


def record_outbox_event(
    session: Session,
    *,
    event_type: str,
    entity: str,
    entity_id: uuid.UUID,
    payload: dict[str, Any] | None = None,
) -> OutboxEvent:
    """Add an outbox event. The caller commits (or rolls back) the transaction.

    Not committing is deliberate: the event must land in the same transaction as
    the change it describes, so it can never exist without the change or be
    missing when the change commits. Call sites write the business row first and
    the event afterwards, so an injected raise rolls back both.
    """
    if event_type not in EVENT_TYPES:
        raise ValueError(f"unknown outbox event type: {event_type}")
    entry = OutboxEvent(
        event_type=event_type,
        entity=entity,
        entity_id=entity_id,
        payload=payload,
    )
    session.add(entry)
    return entry
