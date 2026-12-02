"""Address book for the authenticated user."""

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from sqlmodel import col, select

from app.api.deps import CurrentUser, SessionDep
from app.models import Message, get_datetime_utc
from app.shop.models import Address
from app.shop.schemas import (
    AddressCreate,
    AddressesPublic,
    AddressPublic,
    AddressUpdate,
)

router = APIRouter(prefix="/addresses", tags=["addresses"])


def _own_address(
    session: SessionDep, user_id: uuid.UUID, address_id: uuid.UUID
) -> Address:
    """Fetch one of the caller's addresses; 404 for someone else's."""
    address = session.get(Address, address_id)
    if address is None or address.user_id != user_id:
        raise HTTPException(status_code=404, detail="Address not found")
    return address


@router.get("/", response_model=AddressesPublic)
def read_addresses(session: SessionDep, current_user: CurrentUser) -> Any:
    """List the caller's addresses, newest first."""
    addresses = session.exec(
        select(Address)
        .where(col(Address.user_id) == current_user.id)
        .order_by(col(Address.created_at).desc(), col(Address.id))
    ).all()
    return AddressesPublic(
        data=[AddressPublic.model_validate(address) for address in addresses],
        count=len(addresses),
    )


@router.post("/", response_model=AddressPublic, status_code=201)
def create_address(
    *, session: SessionDep, current_user: CurrentUser, address_in: AddressCreate
) -> Any:
    """Add an address to the caller's address book."""
    address = Address.model_validate(address_in, update={"user_id": current_user.id})
    session.add(address)
    session.commit()
    session.refresh(address)
    return address


@router.put("/{address_id}", response_model=AddressPublic)
def update_address(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    address_id: uuid.UUID,
    address_in: AddressUpdate,
) -> Any:
    """Update one of the caller's addresses."""
    address = _own_address(session, current_user.id, address_id)
    address.sqlmodel_update(address_in.model_dump(exclude_unset=True))
    address.updated_at = get_datetime_utc()
    session.add(address)
    session.commit()
    session.refresh(address)
    return address


@router.delete("/{address_id}", response_model=Message)
def delete_address(
    *, session: SessionDep, current_user: CurrentUser, address_id: uuid.UUID
) -> Message:
    """Delete one of the caller's addresses."""
    address = _own_address(session, current_user.id, address_id)
    session.delete(address)
    session.commit()
    return Message(message="Address deleted successfully")
