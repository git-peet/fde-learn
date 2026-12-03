"""Superuser review moderation: soft hide and unhide.

The row survives either way; hiding records who hid it and why, and the audit
trail keeps the history. No outbox event is written: the outbox vocabulary is
the order lifecycle, and reviews are catalogue content.
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import CurrentUser, SessionDep, get_current_active_superuser
from app.reviews import service
from app.reviews.schemas import ReviewModeration, ReviewPublic

router = APIRouter(
    prefix="/admin/reviews",
    tags=["admin-reviews"],
    dependencies=[Depends(get_current_active_superuser)],
)


@router.patch("/{review_id}/hide", response_model=ReviewPublic)
def hide_review(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    review_id: uuid.UUID,
    payload: ReviewModeration,
) -> Any:
    """Hide a review with a recorded reason; the row survives."""
    try:
        review = service.hide_review(
            session,
            review_id=review_id,
            moderator_id=current_user.id,
            reason=payload.reason,
        )
    except service.ReviewNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return service.review_payload(session, review)


@router.patch("/{review_id}/unhide", response_model=ReviewPublic)
def unhide_review(
    *, session: SessionDep, current_user: CurrentUser, review_id: uuid.UUID
) -> Any:
    """Restore a hidden review to the public list and the aggregate."""
    try:
        review = service.unhide_review(
            session,
            review_id=review_id,
            moderator_id=current_user.id,
        )
    except service.ReviewNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return service.review_payload(session, review)
