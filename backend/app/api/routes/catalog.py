"""Public catalogue reads: categories, product list and product detail.

Every route here is unauthenticated. Only active products are listed, and an
inactive product behaves exactly like a missing one (404) so its existence does
not leak.

Money is compared as integer cents; text search is a literal, case-insensitive
``ILIKE`` match and LIKE metacharacters in the query are escaped so that ``%``
or ``_`` match themselves.
"""

from enum import StrEnum
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from sqlmodel import col, func, or_, select

from app.api.deps import SessionDep
from app.catalog.models import Category, Product
from app.catalog.schemas import (
    CategoriesPublic,
    CategoryPublic,
    ProductDetailPublic,
    ProductPublic,
    ProductsPublic,
)
from app.reviews import service as review_service
from app.reviews.schemas import ReviewsPublic

router = APIRouter(tags=["catalog"])

SkipParam = Annotated[int, Query(ge=0, description="Rows to skip")]
LimitParam = Annotated[int, Query(ge=1, le=100, description="Rows to return")]
PriceParam = Annotated[int | None, Query(ge=0, description="Price bound in cents")]


class ProductSort(StrEnum):
    """Allowed sort orders; anything else is rejected with 422."""

    NEWEST = "newest"
    PRICE_ASC = "price_asc"
    PRICE_DESC = "price_desc"
    NAME_ASC = "name_asc"


def _escape_like(term: str) -> str:
    """Escape LIKE metacharacters so user input matches literally."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _product_order(sort: ProductSort) -> tuple[Any, ...]:
    """Deterministic ordering: every sort ends with an id tie-break."""
    match sort:
        case ProductSort.NEWEST:
            return (col(Product.created_at).desc(), col(Product.id).desc())
        case ProductSort.PRICE_ASC:
            return (col(Product.price_cents).asc(), col(Product.id).asc())
        case ProductSort.PRICE_DESC:
            return (col(Product.price_cents).desc(), col(Product.id).asc())
        case ProductSort.NAME_ASC:
            return (col(Product.name).asc(), col(Product.id).asc())


@router.get("/categories", response_model=CategoriesPublic)
def read_categories(session: SessionDep) -> Any:
    """List every category with the total category count."""
    categories = session.exec(
        select(Category).order_by(col(Category.name), col(Category.id))
    ).all()
    count = session.exec(select(func.count()).select_from(Category)).one()
    return CategoriesPublic(
        data=[CategoryPublic.model_validate(category) for category in categories],
        count=count,
    )


@router.get("/products", response_model=ProductsPublic)
def read_products(
    session: SessionDep,
    category: Annotated[str | None, Query(max_length=120)] = None,
    min_price_cents: PriceParam = None,
    max_price_cents: PriceParam = None,
    in_stock: bool | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    sort: ProductSort = ProductSort.NEWEST,
    skip: SkipParam = 0,
    limit: LimitParam = 20,
) -> Any:
    """List active products with filters, deterministic sort and pagination."""
    if (
        min_price_cents is not None
        and max_price_cents is not None
        and min_price_cents > max_price_cents
    ):
        raise HTTPException(
            status_code=422,
            detail="min_price_cents must not be greater than max_price_cents",
        )

    filters: list[Any] = [col(Product.is_active).is_(True)]

    if category is not None:
        filters.append(
            col(Product.category_id).in_(
                select(col(Category.id)).where(col(Category.slug) == category)
            )
        )
    if min_price_cents is not None:
        filters.append(col(Product.price_cents) >= min_price_cents)
    if max_price_cents is not None:
        filters.append(col(Product.price_cents) <= max_price_cents)
    if in_stock is True:
        filters.append(col(Product.stock_qty) > 0)
    elif in_stock is False:
        filters.append(col(Product.stock_qty) == 0)

    term = q.strip() if q is not None else ""
    if term:
        pattern = f"%{_escape_like(term)}%"
        filters.append(
            or_(
                col(Product.name).ilike(pattern, escape="\\"),
                col(Product.description).ilike(pattern, escape="\\"),
            )
        )

    count = session.exec(
        select(func.count()).select_from(Product).where(*filters)
    ).one()
    products = session.exec(
        select(Product)
        .where(*filters)
        .order_by(*_product_order(sort))
        .offset(skip)
        .limit(limit)
    ).all()
    return ProductsPublic(
        data=[ProductPublic.model_validate(product) for product in products],
        count=count,
    )


@router.get("/products/{slug}", response_model=ProductDetailPublic)
def read_product(session: SessionDep, slug: str) -> Any:
    """Return one active product by slug; inactive or missing both 404."""
    product = session.exec(
        select(Product).where(
            col(Product.slug) == slug, col(Product.is_active).is_(True)
        )
    ).first()
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    average, count = review_service.rating_summary(session, product_id=product.id)
    return ProductDetailPublic(
        **ProductPublic.model_validate(product).model_dump(),
        rating_average=average,
        review_count=count,
    )


@router.get("/products/{slug}/reviews", response_model=ReviewsPublic)
def read_product_reviews(
    session: SessionDep,
    slug: str,
    skip: SkipParam = 0,
    limit: LimitParam = 20,
) -> Any:
    """Visible reviews for one product, newest first, plus the aggregate."""
    product = session.exec(
        select(Product).where(
            col(Product.slug) == slug, col(Product.is_active).is_(True)
        )
    ).first()
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")

    average, count = review_service.rating_summary(session, product_id=product.id)
    rows = review_service.visible_reviews(
        session, product_id=product.id, skip=skip, limit=limit
    )
    return ReviewsPublic(data=rows, count=count, rating_average=average)
