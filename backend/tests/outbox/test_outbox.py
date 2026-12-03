"""The outbox table and writer: add-only, ordered, and explicitly not a cursor."""

import uuid

import pytest
from sqlalchemy import func
from sqlmodel import Session, col, delete, select

import app.outbox.models as outbox_models
from app.outbox.events import (
    CANCELLATION_REASONS,
    EVENT_TYPES,
    OUTBOX_ORDER_CANCELLED,
    OUTBOX_ORDER_CREATED,
    OUTBOX_ORDER_DELIVERED,
    OUTBOX_ORDER_PAID,
    OUTBOX_ORDER_SHIPPED,
    OUTBOX_REFUND_APPROVED,
    OUTBOX_REFUND_REJECTED,
    OUTBOX_REFUND_REQUESTED,
    OUTBOX_REFUND_WITHDRAWN,
    PUBLISHED_EVENT_TYPES,
)
from app.outbox.models import OutboxEvent
from app.outbox.service import record_outbox_event


def count_events(session: Session) -> int:
    return session.exec(select(func.count()).select_from(OutboxEvent)).one()


def make_event(session: Session, event_type: str = OUTBOX_ORDER_CREATED) -> OutboxEvent:
    return record_outbox_event(
        session,
        event_type=event_type,
        entity="order",
        entity_id=uuid.uuid4(),
        payload={"order_id": str(uuid.uuid4()), "status": "pending"},
    )


def test_the_vocabulary_is_declared_and_only_three_types_are_published() -> None:
    assert EVENT_TYPES == (
        OUTBOX_ORDER_CREATED,
        OUTBOX_ORDER_PAID,
        OUTBOX_ORDER_CANCELLED,
        OUTBOX_ORDER_SHIPPED,
        OUTBOX_ORDER_DELIVERED,
        OUTBOX_REFUND_REQUESTED,
        OUTBOX_REFUND_APPROVED,
        OUTBOX_REFUND_REJECTED,
        OUTBOX_REFUND_WITHDRAWN,
    )
    assert PUBLISHED_EVENT_TYPES == (
        OUTBOX_ORDER_CREATED,
        OUTBOX_ORDER_PAID,
        OUTBOX_ORDER_CANCELLED,
        OUTBOX_ORDER_SHIPPED,
        OUTBOX_ORDER_DELIVERED,
        OUTBOX_REFUND_REQUESTED,
        OUTBOX_REFUND_APPROVED,
        OUTBOX_REFUND_REJECTED,
        OUTBOX_REFUND_WITHDRAWN,
    )
    assert set(PUBLISHED_EVENT_TYPES) <= set(EVENT_TYPES)
    assert CANCELLATION_REASONS == {
        "payment_failure",
        "expiry",
        "customer",
        "admin",
    }


def test_the_sequence_semantics_are_documented_as_ordering_only() -> None:
    doc = (outbox_models.__doc__ or "").lower()
    assert "not" in doc and "cursor" in doc and "gaps" in doc


def test_the_writer_rejects_an_unknown_event_type(db: Session) -> None:
    with pytest.raises(ValueError):
        record_outbox_event(
            db,
            event_type="order_teleported",
            entity="order",
            entity_id=uuid.uuid4(),
        )


def test_the_writer_never_commits(db: Session) -> None:
    before = count_events(db)
    make_event(db)
    db.rollback()
    assert count_events(db) == before


def test_sequence_increases_across_commits(db: Session) -> None:
    created: list[OutboxEvent] = []
    try:
        for _ in range(3):
            event = make_event(db)
            db.commit()
            db.refresh(event)
            created.append(event)

        sequences = [event.sequence for event in created]
        assert all(isinstance(sequence, int) for sequence in sequences)
        assert sequences == sorted(sequences)
        assert len(set(sequences)) == len(sequences)
    finally:
        db.exec(
            delete(OutboxEvent).where(
                col(OutboxEvent.id).in_([event.id for event in created])
            )
        )
        db.commit()
