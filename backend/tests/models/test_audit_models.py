"""Database-level tests for the audit log table (P3.3)."""

import uuid
from collections.abc import Generator

import pytest
from sqlalchemy import inspect
from sqlmodel import Session, delete

from app.audit.models import AuditLog
from app.audit.service import record_audit
from app.core.db import engine
from app.models import User


@pytest.fixture(autouse=True)
def clean_audit(db: Session) -> Generator[None]:
    try:
        yield
    finally:
        db.rollback()
        db.exec(delete(AuditLog))
        db.commit()


def test_audit_log_columns_and_indexes() -> None:
    inspector = inspect(engine)
    assert "audit_log" in inspector.get_table_names()

    columns = {column["name"] for column in inspector.get_columns("audit_log")}
    assert columns == {
        "id",
        "actor_user_id",
        "action",
        "entity",
        "entity_id",
        "data",
        "created_at",
    }
    # Append-only: there is no updated_at.
    assert "updated_at" not in columns

    indexes = {index["name"] for index in inspector.get_indexes("audit_log")}
    assert {"ix_audit_log_entity", "ix_audit_log_created_at"} <= indexes


def test_record_audit_stores_a_json_payload(db: Session) -> None:
    entity_id = uuid.uuid4()

    entry = record_audit(
        db,
        action="late_payment_refunded",
        entity="payment",
        entity_id=entity_id,
        data={"order_id": str(uuid.uuid4()), "refund_status": "succeeded"},
    )
    db.commit()
    db.refresh(entry)

    assert entry.id is not None
    assert entry.actor_user_id is None
    assert entry.data is not None
    assert entry.data["refund_status"] == "succeeded"
    assert entry.created_at.tzinfo is not None


def test_record_audit_accepts_an_actor(db: Session) -> None:
    user = User(
        email=f"audit-{uuid.uuid4().hex[:8]}@example.com", hashed_password="x"
    )
    db.add(user)
    db.flush()

    entry = record_audit(
        db,
        action="manual_check",
        entity="order",
        entity_id=uuid.uuid4(),
        actor_user_id=user.id,
    )
    db.commit()

    assert entry.actor_user_id == user.id

    db.exec(delete(AuditLog))
    db.exec(delete(User).where(User.id == user.id))
    db.commit()
