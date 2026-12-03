"""Customer reviews: purchase-verified create, edit, and the caller's own list."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import CurrentUser, SessionDep
from app.orders.state import CheckoutConflict
from app.reviews import service
from app.reviews.schemas import ReviewCreate, ReviewPublic, ReviewUpdate

router = APIRouter(prefix="/reviews", tags=["reviews"])


def _not_found(exc: Exception) -> HTTPException:
    return HTTPException(status_code=404, detail=str(exc))


@router.post("", response_model=ReviewPublic, status_code=201)
def create_review(
    *, session: SessionDep, current_user: CurrentUser, payload: ReviewCreate
) -> Any:
    """Review one of the caller's delivered purchases."""
    try:
        review = service.create_review(
            session,
            user_id=current_user.id,
            order_item_id=payload.order_item_id,
            rating=payload.rating,
            body=payload.body,
        )
    except service.ReviewNotFound as exc:
        raise _not_found(exc) from exc
    except CheckoutConflict as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return service.review_payload(session, review)


@router.patch("/{review_id}", response_model=ReviewPublic)
def edit_review(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    review_id: uuid.UUID,
    payload: ReviewUpdate,
) -> Any:
    """Edit the caller's own review; a hidden review stays hidden."""
    try:
        review = service.edit_review(
            session,
            user_id=current_user.id,
            review_id=review_id,
            rating=payload.rating,
            body=payload.body,
        )
    except service.ReviewNotFound as exc:
        raise _not_found(exc) from exc
    return service.review_payload(session, review)


@router.get("/mine", response_model=list[ReviewPublic])
def read_my_reviews(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    skip: Annotated[int, Query(ge=0, description="Rows to skip")] = 0,
    limit: Annotated[int, Query(ge=1, le=100, description="Rows to return")] = 20,
) -> Any:
    """The caller's reviews, newest first, each carrying its order item."""
    return service.list_my_reviews(
        session, user_id=current_user.id, skip=skip, limit=limit
    )
