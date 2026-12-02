"""Superuser-only administration of the catalogue.

Every route on this router requires an active superuser: the dependency is
declared once on the router so a route added later cannot be left unprotected
by accident.

Contract used here:

- 201 on create, 200 on update and delete (``Message`` body);
- 409 when a slug is taken or a referenced row blocks a delete
  (``ON DELETE RESTRICT``), always without destroying anything;
- 400 for an invalid category reference or a one-nesting-level violation;
- 404 for a missing resource; 422 for schema violations.

Writes set ``updated_at`` explicitly because the tables deliberately have no
database trigger. ``IntegrityError`` is always mapped to 409 so a database
constraint never surfaces as a 500.
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, func, select

from app.api.deps import SessionDep, get_current_active_superuser
from app.catalog.models import Category, Product, StockMovement
from app.catalog.schemas import (
    CategoryAdmin,
    CategoryCreate,
    CategoryUpdate,
    ProductAdmin,
    ProductCreate,
    ProductsAdmin,
    ProductUpdate,
    StockAdjustmentCreate,
    StockAdjustmentResult,
    StockMovementAdmin,
)
from app.models import Message, get_datetime_utc

router = APIRouter(
    prefix="/admin",
    tags=["admin-catalog"],
    dependencies=[Depends(get_current_active_superuser)],
)


def _get_category(session: Session, category_id: uuid.UUID) -> Category:
    category = session.get(Category, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")
    return category


def _get_product(session: Session, product_id: uuid.UUID) -> Product:
    product = session.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return product


def _referenced_category(session: Session, category_id: uuid.UUID) -> Category:
    category = session.get(Category, category_id)
    if category is None:
        raise HTTPException(
            status_code=400,
            detail="category_id does not reference an existing category",
        )
    return category


def _ensure_slug_free(
    session: Session,
    model: type[Category] | type[Product],
    slug: str,
    exclude_id: uuid.UUID | None = None,
) -> None:
    statement = select(model).where(col(model.slug) == slug)
    if exclude_id is not None:
        statement = statement.where(col(model.id) != exclude_id)
    if session.exec(statement).first() is not None:
        kind = "category" if model is Category else "product"
        raise HTTPException(
            status_code=409,
            detail=f"A {kind} with this slug already exists",
        )


def _commit(session: Session, conflict_detail: str) -> None:
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status_code=409, detail=conflict_detail) from None


def _ensure_parent_is_allowed(
    session: Session,
    category_id: uuid.UUID,
    parent_id: uuid.UUID,
) -> None:
    if parent_id == category_id:
        raise HTTPException(
            status_code=400, detail="A category cannot be its own parent"
        )
    parent = session.get(Category, parent_id)
    if parent is None:
        raise HTTPException(
            status_code=400,
            detail="parent_id does not reference an existing category",
        )
    if parent.parent_id is not None:
        raise HTTPException(
            status_code=400, detail="Categories support only one nesting level"
        )


@router.post("/categories", response_model=CategoryAdmin, status_code=201)
def create_category(*, session: SessionDep, category_in: CategoryCreate) -> Any:
    """Create a category."""
    if category_in.parent_id is not None:
        parent = session.get(Category, category_in.parent_id)
        if parent is None:
            raise HTTPException(
                status_code=400,
                detail="parent_id does not reference an existing category",
            )
        if parent.parent_id is not None:
            raise HTTPException(
                status_code=400,
                detail="Categories support only one nesting level",
            )

    _ensure_slug_free(session, Category, category_in.slug)

    category = Category.model_validate(category_in)
    session.add(category)
    _commit(session, "A category with this slug already exists")
    session.refresh(category)
    return category


@router.put("/categories/{category_id}", response_model=CategoryAdmin)
def update_category(
    *, session: SessionDep, category_id: uuid.UUID, category_in: CategoryUpdate
) -> Any:
    """Update a category; only the supplied fields change."""
    category = _get_category(session, category_id)
    updates = category_in.model_dump(exclude_unset=True)

    if "slug" in updates:
        _ensure_slug_free(session, Category, updates["slug"], exclude_id=category_id)
    if "parent_id" in updates and updates["parent_id"] is not None:
        _ensure_parent_is_allowed(session, category_id, updates["parent_id"])
        child_count = session.exec(
            select(func.count())
            .select_from(Category)
            .where(col(Category.parent_id) == category_id)
        ).one()
        if child_count:
            raise HTTPException(
                status_code=400,
                detail="A category with children cannot become a child category",
            )

    category.sqlmodel_update(updates)
    category.updated_at = get_datetime_utc()
    _commit(session, "A category with this slug already exists")
    session.refresh(category)
    return category


@router.delete("/categories/{category_id}", response_model=Message)
def delete_category(*, session: SessionDep, category_id: uuid.UUID) -> Message:
    """Delete an empty category; refuse when anything still references it."""
    category = _get_category(session, category_id)

    product_count = session.exec(
        select(func.count())
        .select_from(Product)
        .where(col(Product.category_id) == category_id)
    ).one()
    if product_count:
        raise HTTPException(
            status_code=409,
            detail=(
                f"{product_count} product(s) still reference this category; "
                "move or delete them first"
            ),
        )

    child_count = session.exec(
        select(func.count())
        .select_from(Category)
        .where(col(Category.parent_id) == category_id)
    ).one()
    if child_count:
        raise HTTPException(
            status_code=409,
            detail="Child categories still reference this category",
        )

    session.delete(category)
    _commit(session, "Category is still referenced")
    return Message(message="Category deleted successfully")


@router.get("/products", response_model=ProductsAdmin)
def read_products_admin(
    session: SessionDep,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    is_active: bool | None = None,
) -> Any:
    """List products for the admin table, including inactive ones."""
    filters: list[Any] = []
    if is_active is not None:
        filters.append(col(Product.is_active).is_(is_active))

    count = session.exec(
        select(func.count()).select_from(Product).where(*filters)
    ).one()
    products = session.exec(
        select(Product)
        .where(*filters)
        .order_by(col(Product.name), col(Product.id))
        .offset(skip)
        .limit(limit)
    ).all()
    return ProductsAdmin(
        data=[ProductAdmin.model_validate(product) for product in products],
        count=count,
    )


@router.post("/products", response_model=ProductAdmin, status_code=201)
def create_product(*, session: SessionDep, product_in: ProductCreate) -> Any:
    """Create a product."""
    _referenced_category(session, product_in.category_id)
    _ensure_slug_free(session, Product, product_in.slug)

    product = Product.model_validate(product_in)
    session.add(product)
    _commit(session, "A product with this slug already exists")
    session.refresh(product)
    return product


@router.put("/products/{product_id}", response_model=ProductAdmin)
def update_product(
    *, session: SessionDep, product_id: uuid.UUID, product_in: ProductUpdate
) -> Any:
    """Update a product; only the supplied fields change."""
    product = _get_product(session, product_id)
    updates = product_in.model_dump(exclude_unset=True)

    if "category_id" in updates:
        if updates["category_id"] is None:
            raise HTTPException(
                status_code=400,
                detail="A product must always reference a category",
            )
        _referenced_category(session, updates["category_id"])
    if "slug" in updates:
        _ensure_slug_free(session, Product, updates["slug"], exclude_id=product_id)

    product.sqlmodel_update(updates)
    product.updated_at = get_datetime_utc()
    _commit(session, "A product with this slug already exists")
    session.refresh(product)
    return product


@router.delete("/products/{product_id}", response_model=Message)
def delete_product(*, session: SessionDep, product_id: uuid.UUID) -> Message:
    """Delete a product that nothing references yet."""
    product = _get_product(session, product_id)

    session.delete(product)
    _commit(session, "Product is still referenced")
    return Message(message="Product deleted successfully")


@router.post(
    "/products/{product_id}/stock",
    response_model=StockAdjustmentResult,
    status_code=201,
)
def adjust_product_stock(
    *,
    session: SessionDep,
    product_id: uuid.UUID,
    adjustment: StockAdjustmentCreate,
) -> Any:
    """Adjust a product's stock and record the change in the ledger.

    The stock update and the ledger insert share one transaction, and the
    update is guarded in SQL (``stock_qty + delta >= 0``) instead of being a
    read-modify-write, so two concurrent adjustments cannot drive stock below
    zero. ``RETURNING`` supplies the new quantity without a second read.
    """
    _get_product(session, product_id)

    statement = (
        update(Product)
        .where(
            col(Product.id) == product_id,
            col(Product.stock_qty) + adjustment.delta >= 0,
        )
        .values(
            stock_qty=col(Product.stock_qty) + adjustment.delta,
            updated_at=get_datetime_utc(),
        )
        .returning(col(Product.stock_qty))
    )
    new_quantity = session.exec(statement).scalar_one_or_none()

    if new_quantity is None:
        session.rollback()
        current = _get_product(session, product_id)
        raise HTTPException(
            status_code=409,
            detail=(
                "Adjustment would make stock negative; "
                f"current stock is {current.stock_qty}"
            ),
        )

    movement = StockMovement(
        product_id=product_id,
        delta=adjustment.delta,
        reason=adjustment.reason.value,
    )
    session.add(movement)
    _commit(session, "The stock movement could not be recorded")
    session.refresh(movement)

    return StockAdjustmentResult(
        product_id=product_id,
        stock_qty=new_quantity,
        movement=StockMovementAdmin.model_validate(movement),
    )
