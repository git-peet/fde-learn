"""Recording audit rows inside a caller-owned transaction."""

import uuid
from typing import Any

from sqlmodel import Session

from app.audit.models import AuditLog


def record_audit(
    session: Session,
    *,
    action: str,
    entity: str,
    entity_id: uuid.UUID,
    data: dict[str, Any] | None = None,
    actor_user_id: uuid.UUID | None = None,
) -> AuditLog:
    """Add an audit row. The caller commits (or rolls back) the transaction.

    Not committing is deliberate: an audit row must land in the same
    transaction as the change it describes, so it can never exist without the
    change or be missing when the change commits.
    """
    entry = AuditLog(
        actor_user_id=actor_user_id,
        action=action,
        entity=entity,
        entity_id=entity_id,
        data=data,
    )
    session.add(entry)
    return entry
