"""Deterministic, idempotent catalogue seed.

Why handwritten: this project does not depend on Faker (see
``backend/pyproject.toml``), and adding a dependency for seed data is not
justified. Content is therefore built from per-product fact sets plus a
seeded choice of extra sentences, so every run produces the same catalogue.

Idempotency is by slug (products and categories) and by code (coupons): existing
rows are left untouched and counted as skipped, so running the script twice never
duplicates a row and never overwrites an admin's edits. Coupons are seeded here
so the disposable e2e runner no longer has to create them ad hoc.

Safety: ``main()`` refuses to run unless the connected database name contains
``_test_``. The app database cannot be seeded by accident.

Usage (from ``backend/``)::

    uv run python scripts/seed.py

Run it against the disposable test database with the isolated runner's pytest
pass, or from a throw-away database whose name contains ``_test_``.
"""

import random
import sys
from dataclasses import dataclass
from urllib.parse import urlsplit

from sqlmodel import Session, col, select

from app.catalog.models import Category, Product, StockMovement
from app.shop.models import Coupon
from app.core.config import settings
from app.core.db import engine

SEED = 20260101
OPENING_STOCK_REASON = "opening_stock"

# Deterministic demo coupons. E2E10 is the code the browser specs use; moving it
# here (P5.3) is why scripts/e2e-disposable.sh no longer creates it ad hoc.
COUPONS: tuple[dict[str, object], ...] = (
    {"code": "E2E10", "discount_type": "percent", "percent_off": 10},
    {
        "code": "WELCOME10",
        "discount_type": "percent",
        "percent_off": 10,
        "max_uses": 100,
    },
)
MIN_PRICE_CENTS = 500
MAX_PRICE_CENTS = 40_000
MIN_DESCRIPTION_WORDS = 80
MAX_DESCRIPTION_WORDS = 200

CATEGORIES: tuple[tuple[str, str], ...] = (
    ("coffee-beans", "Coffee beans"),
    ("espresso-blends", "Espresso blends"),
    ("brewers", "Brewers"),
    ("grinders", "Grinders"),
    ("filters", "Filters and papers"),
    ("accessories", "Accessories"),
)


@dataclass(frozen=True)
class ProductSpec:
    slug: str
    name: str
    category_slug: str
    price_cents: int
    stock_qty: int
    facts: tuple[str, ...]
    incomplete: bool = False


PRODUCTS: tuple[ProductSpec, ...] = (
    ProductSpec(
        "ethiopia-guji-natural-250g",
        "Ethiopia Guji Natural 250 g",
        "coffee-beans",
        1890,
        24,
        (
            "Grown in the Guji zone of southern Ethiopia at around 2,000 metres.",
            "Natural process, dried on raised beds for roughly eighteen days.",
            "Cup profile: blueberry, jasmine and a syrupy body.",
            "Light roast, developed for filter brewing.",
            "Whole beans in a 250 g bag with the roast date printed on it.",
        ),
    ),
    ProductSpec(
        "colombia-huila-washed-250g",
        "Colombia Huila Washed 250 g",
        "coffee-beans",
        1590,
        40,
        (
            "Washed Arabica from smallholders around Pitalito in Huila.",
            "Grown between 1,650 and 1,800 metres.",
            "Cup profile: red apple, caramel and a clean finish.",
            "Medium roast that works in filter and espresso.",
            "250 g whole beans, packed within five days of roasting.",
        ),
    ),
    ProductSpec(
        "brazil-cerrado-pulped-natural-1kg",
        "Brazil Cerrado Pulped Natural 1 kg",
        "coffee-beans",
        3490,
        12,
        (
            "Pulped natural Arabica from the Cerrado Mineiro region.",
            "A sweet base coffee that many espresso blends are built on.",
            "Cup profile: hazelnut, milk chocolate and low acidity.",
            "Medium roast in a 1 kg bag for regular home use.",
        ),
    ),
    ProductSpec(
        "kenya-nyeri-aa-250g",
        "Kenya Nyeri AA 250 g",
        "coffee-beans",
        2190,
        0,
        (
            "Kenya AA screen from cooperatives near Nyeri.",
            "Washed process with a long fermentation and a final soak.",
            "Cup profile: blackcurrant, tomato leaf and bright acidity.",
            "Light-medium roast for filter brewing.",
            "250 g whole beans.",
        ),
    ),
    ProductSpec(
        "sumatra-mandheling-250g",
        "Sumatra Mandheling 250 g",
        "coffee-beans",
        1750,
        18,
        (
            "Wet-hulled Arabica from the Lake Toba region of Sumatra.",
            "Cup profile: cedar, dark chocolate and a heavy body.",
            "Medium-dark roast.",
        ),
        incomplete=True,
    ),
    ProductSpec(
        "guatemala-antigua-honey-250g",
        "Guatemala Antigua Honey 250 g",
        "coffee-beans",
        1950,
        6,
        (
            "Honey-processed Bourbon from the Antigua valley.",
            "Grown at 1,550 to 1,700 metres under regular volcanic ash.",
            "Cup profile: orange marmalade, panela and a rounded acidity.",
            "Medium roast for filter or immersion brewing.",
            "250 g whole beans.",
        ),
    ),
    ProductSpec(
        "decaf-colombia-sugarcane-250g",
        "Decaf Colombia Sugarcane 250 g",
        "coffee-beans",
        1690,
        30,
        (
            "Colombian Arabica decaffeinated with sugarcane ethyl acetate.",
            "Cup profile: cocoa nib, plum and a soft finish.",
            "Medium roast that keeps sweetness without the caffeine.",
            "250 g whole beans, suitable for evening brewing.",
        ),
    ),
    ProductSpec(
        "house-filter-blend-1kg",
        "House Filter Blend 1 kg",
        "coffee-beans",
        2790,
        55,
        (
            "House filter blend of Brazilian and Colombian Arabica.",
            "Built for consistency: the recipe only changes when a component runs out.",
            "Cup profile: almond, brown sugar and a light citric edge.",
            "Medium roast, available as whole beans or ground to order.",
            "1 kg bag for weekly brewing.",
        ),
    ),
    ProductSpec(
        "espresso-romano-blend-250g",
        "Espresso Romano Blend 250 g",
        "espresso-blends",
        1490,
        33,
        (
            "Espresso blend of Brazilian and Indian Arabica with a little Robusta.",
            "Cup profile: dark cocoa, roasted hazelnut and a persistent crema.",
            "Medium-dark roast, dialled in for 18 g in and 36 g out.",
            "250 g whole beans.",
        ),
    ),
    ProductSpec(
        "milano-dark-espresso-1kg",
        "Milano Dark Espresso 1 kg",
        "espresso-blends",
        3890,
        9,
        (
            "Dark espresso blend designed for milk drinks and office machines.",
            "Cup profile: bittersweet chocolate, walnut and molasses.",
            "Roasted darker than the house espresso so it cuts through milk.",
            "1 kg bag, whole beans.",
        ),
    ),
    ProductSpec(
        "single-origin-espresso-brazil-250g",
        "Single Origin Espresso Brazil 250 g",
        "espresso-blends",
        1790,
        21,
        (
            "Single origin espresso from one farm in Minas Gerais.",
            "Cup profile: peanut brittle, caramel and low acidity.",
            "Medium roast, forgiving on short extractions.",
            "250 g whole beans.",
        ),
    ),
    ProductSpec(
        "decaf-espresso-blend-250g",
        "Decaf Espresso Blend 250 g",
        "espresso-blends",
        1550,
        0,
        (
            "Decaf espresso blend of sugarcane-process Colombian and Brazilian beans.",
            "Cup profile: cocoa, dried fig and a syrupy body.",
            "Medium-dark roast for espresso and milk drinks.",
            "250 g whole beans.",
        ),
    ),
    ProductSpec(
        "chemex-6-cup-brewer",
        "Chemex 6-Cup Brewer",
        "brewers",
        4990,
        7,
        (
            "Borosilicate glass brewer with a wooden collar and leather tie.",
            "Brews up to 900 ml in a single pour-over session.",
            "The thick paper filter produces a very clean cup.",
            "The glass is dishwasher safe; wash the collar by hand.",
            "Requires Chemex filters, which are sold separately.",
        ),
    ),
    ProductSpec(
        "v60-02-ceramic-dripper",
        "Hario V60 02 Ceramic Dripper",
        "brewers",
        2990,
        14,
        (
            "Glazed ceramic cone for one to four cups with a 60 degree wall angle.",
            "One large hole and spiral ribs encourage an even extraction.",
            "Takes size 02 paper filters.",
            "Hand wash recommended to protect the glaze.",
        ),
    ),
    ProductSpec(
        "french-press-1l",
        "French Press 1 L",
        "brewers",
        2450,
        25,
        (
            "Double-walled stainless steel press with a one litre capacity.",
            "Four-level filtration with a fine mesh screen.",
            "Keeps coffee warm for about 45 minutes.",
            "Dishwasher safe.",
        ),
    ),
    ProductSpec(
        "aeropress-clear",
        "AeroPress Clear",
        "brewers",
        3990,
        11,
        (
            "Clear Tritan press for one to three cups of immersion-filtered coffee.",
            "Includes a scoop, a stirrer and 350 paper filters.",
            "Works best with a fine-to-medium grind and a one to two minute steep.",
            "Compact enough to travel with.",
        ),
    ),
    ProductSpec(
        "moka-pot-3-cup",
        "Moka Pot 3 Cup",
        "brewers",
        2890,
        19,
        (
            "Aluminium stovetop pot brewing three small cups.",
            "Works on gas and electric hobs, but not on induction.",
            "Produces a strong, espresso-like concentrate.",
            "Hand wash and dry to keep the finish.",
        ),
    ),
    ProductSpec(
        "cold-brew-tower",
        "Cold Brew Tower",
        "brewers",
        18900,
        2,
        (
            "Glass cold brew tower with a slow drip rate over ice.",
            "Produces a concentrate that keeps for about a week refrigerated.",
            "Wooden stand with a glass carafe and a filter chamber.",
        ),
        incomplete=True,
    ),
    ProductSpec(
        "hand-grinder-slim-steel",
        "Hand Grinder Slim Steel",
        "grinders",
        6900,
        8,
        (
            "Stainless steel hand grinder with 38 mm conical burrs.",
            "Stepped adjustment covering filter and espresso ranges.",
            "About 25 g per fill, roughly 60 turns for a filter grind.",
            "Folds down for travel.",
        ),
    ),
    ProductSpec(
        "hand-grinder-pro-38mm",
        "Hand Grinder Pro 38 mm",
        "grinders",
        12900,
        4,
        (
            "Hand grinder with 38 mm burrs, a double bearing and a foldable crank.",
            "Stepless adjustment with a numbered dial.",
            "Around 30 g per fill, aimed at espresso.",
            "Aluminium body with a walnut knob.",
        ),
    ),
    ProductSpec(
        "electric-burr-grinder-compact",
        "Compact Electric Burr Grinder",
        "grinders",
        17900,
        3,
        (
            "Compact electric grinder with 40 mm conical burrs.",
            "Thirty-eight stepped settings from espresso to French press.",
            "The hopper holds 250 g and the catch cup is static-reduced.",
            "Not intended for continuous commercial use.",
        ),
    ),
    ProductSpec(
        "electric-grinder-pro",
        "Electric Grinder Pro",
        "grinders",
        40_000,
        1,
        (
            "Flat burr electric grinder aimed at espresso and filter.",
            "Stepless micrometric adjustment with a digital timer.",
            "Low retention and a magnetic catch cup.",
            "Stainless steel body weighing about six kilograms.",
        ),
    ),
    ProductSpec(
        "travel-grinder-pocket",
        "Pocket Travel Grinder",
        "grinders",
        4500,
        0,
        (
            "Pocket grinder with ceramic burrs and a silicone grip.",
            "Two grind settings: fine and coarse.",
            "Grinds about 15 g per fill.",
            "Light enough for a weekend bag.",
        ),
    ),
    ProductSpec(
        "paper-filters-v60-02-100",
        "V60 02 Paper Filters (100)",
        "filters",
        500,
        100,
        (
            "Unbleached paper filters for size 02 cone drippers.",
            "Pack of 100, folded for a flush fit.",
            "Rinse before brewing to remove papery notes.",
        ),
    ),
    ProductSpec(
        "paper-filters-chemex-100",
        "Chemex Paper Filters (100)",
        "filters",
        790,
        60,
        (
            "Bonded paper filters for the six cup Chemex.",
            "Pack of 100 in the square fold.",
            "Thicker than cone filters, which slows the drawdown.",
        ),
    ),
    ProductSpec(
        "metal-filter-cone",
        "Reusable Metal Cone Filter",
        "filters",
        1990,
        22,
        (
            "Reusable stainless steel cone filter for size 02 drippers.",
            "Lets oils through for a fuller body.",
            "Rinse and dry after every brew.",
        ),
    ),
    ProductSpec(
        "cloth-filter-set",
        "Cloth Filter Set",
        "filters",
        1290,
        15,
        (
            "Cotton cloth filter with a wooden ring for pour-over brewing.",
            "The set includes three cloths.",
            "Boil the cloth between uses and store it wet in the fridge.",
        ),
    ),
    ProductSpec(
        "digital-scale-0-1g",
        "Digital Scale 0.1 g",
        "accessories",
        3490,
        27,
        (
            "Digital scale with 0.1 g resolution and a three kilogram limit.",
            "Built-in timer and automatic tare.",
            "Rechargeable battery with a USB-C port.",
        ),
    ),
    ProductSpec(
        "milk-pitcher-350ml",
        "Milk Pitcher 350 ml",
        "accessories",
        2150,
        18,
        (
            "Stainless steel milk pitcher with a 350 ml capacity.",
            "Tapered spout for latte art.",
            "Dishwasher safe.",
        ),
    ),
    ProductSpec(
        "espresso-tamper-51mm",
        "Espresso Tamper 51 mm",
        "accessories",
        2590,
        5,
        (
            "Stainless steel tamper with a 51 mm base.",
            "Flat base and a rounded handle.",
            "Fits most 51 mm baskets.",
        ),
        incomplete=True,
    ),
)

INCOMPLETE_SENTENCE = (
    "The manufacturer has not published complete specifications for this item "
    "yet, so dimensions, materials and weights are unconfirmed and may change."
)

CATEGORY_SENTENCES: dict[str, tuple[str, ...]] = {
    "coffee-beans": (
        "Best brewed as filter coffee with water between 92 and 94 degrees Celsius.",
        "Let the bag rest for a week after the roast date for a sweeter cup.",
        "Store it sealed, away from light and heat, and use it within six weeks.",
        "A 1:16 coffee to water ratio is a sensible starting point.",
        "The beans are roasted in small batches and bagged the same week.",
    ),
    "espresso-blends": (
        "Start with a 1:2 ratio in about 28 seconds and adjust the grind from there.",
        "Works well as a flat white, a cortado or a straight shot.",
        "The blend is roasted for espresso but also brews acceptably in a moka pot.",
        "Rest the bag for five to seven days after roasting before dialling in.",
        "Store sealed and away from heat; the crema fades as the bag ages.",
    ),
    "brewers": (
        "Rinse the brewer with hot water before use to preheat it.",
        "A medium grind with a slow, steady pour gives the most even extraction.",
        "Let the brewer cool before washing it to avoid thermal shock.",
        "Replacement parts are available for the wear-prone pieces.",
        "The instruction leaflet includes a starter recipe in grams and millilitres.",
    ),
    "grinders": (
        "Clean the burrs with a brush every few weeks; never wash them with water.",
        "Grind size matters more than grind time, so adjust in small steps.",
        "A finer grind increases extraction; a coarser one reduces it.",
        "Static is lower when the beans are slightly rested after roasting.",
        "The grinder is designed for home volumes rather than cafe throughput.",
    ),
    "filters": (
        "Rinse paper filters with hot water before brewing to remove papery notes.",
        "A rinsed filter also preheats the brewer, which keeps the brew hotter.",
        "Store paper filters dry and flat so the folds keep their shape.",
        "Compost paper filters after use; the cloth and metal ones are reusable.",
        "Using the wrong filter size changes the drawdown time noticeably.",
    ),
    "accessories": (
        "Rinse and dry it after every use to keep the finish.",
        "A small drop of dish soap is enough; abrasive cleaners dull the surface.",
        "It packs into a kitchen drawer without taking much space.",
        "The item is covered by the usual two year consumer warranty in the EU.",
        "Pair it with a scale and a timer for repeatable results.",
    ),
}

GENERIC_SENTENCES: tuple[str, ...] = (
    "Ships from the roastery in Amsterdam within two working days.",
    "Orders placed before noon are packed the same day.",
    "Packaging is recyclable paper and card, with no plastic filler.",
    "Send it back unused within thirty days if it is not what you expected.",
    "Care instructions are printed on the inside of the box.",
    "This item is a regular stock line and is usually replenished within a week.",
    "Questions about it go to the roastery's own support inbox, not a call centre.",
    "The product is stored in a dry, cool room before dispatch.",
)


@dataclass(frozen=True)
class CategorySeed:
    slug: str
    name: str


@dataclass(frozen=True)
class ProductSeed:
    slug: str
    name: str
    category_slug: str
    price_cents: int
    stock_qty: int
    description: str
    incomplete: bool


@dataclass(frozen=True)
class CatalogueSeed:
    categories: tuple[CategorySeed, ...]
    products: tuple[ProductSeed, ...]


@dataclass(frozen=True)
class SeedReport:
    created_categories: int
    skipped_categories: int
    created_products: int
    skipped_products: int
    created_movements: int
    created_coupons: int = 0
    skipped_coupons: int = 0


def _word_count(text: str) -> int:
    return len(text.split())


def build_description(spec: ProductSpec) -> str:
    """Compose a deterministic 80-200 word description for one product."""
    rng = random.Random(f"{SEED}:{spec.slug}")
    sentences = list(spec.facts)
    if spec.incomplete:
        sentences.append(INCOMPLETE_SENTENCE)

    pool = list(CATEGORY_SENTENCES[spec.category_slug]) + list(GENERIC_SENTENCES)
    rng.shuffle(pool)
    optional = iter(pool)

    while _word_count(" ".join(sentences)) < MIN_DESCRIPTION_WORDS:
        try:
            sentences.append(next(optional))
        except StopIteration:
            break

    while _word_count(" ".join(sentences)) > MAX_DESCRIPTION_WORDS and len(
        sentences
    ) > len(spec.facts) + (1 if spec.incomplete else 0):
        sentences.pop()

    description = " ".join(sentences)
    words = _word_count(description)
    if not MIN_DESCRIPTION_WORDS <= words <= MAX_DESCRIPTION_WORDS:
        raise ValueError(
            f"{spec.slug}: description has {words} words, expected "
            f"{MIN_DESCRIPTION_WORDS}-{MAX_DESCRIPTION_WORDS}"
        )
    return description


def build_catalogue() -> CatalogueSeed:
    """Build the whole catalogue payload. Deterministic for a fixed SEED."""
    return CatalogueSeed(
        categories=tuple(CategorySeed(slug, name) for slug, name in CATEGORIES),
        products=tuple(
            ProductSeed(
                slug=spec.slug,
                name=spec.name,
                category_slug=spec.category_slug,
                price_cents=spec.price_cents,
                stock_qty=spec.stock_qty,
                description=build_description(spec),
                incomplete=spec.incomplete,
            )
            for spec in PRODUCTS
        ),
    )


def is_disposable_database(database_url: str) -> bool:
    """True only for database names that look disposable (contain ``_test_``)."""
    path = urlsplit(database_url.replace("+psycopg", "")).path
    database_name = path.lstrip("/")
    return "_test_" in database_name


def seed_catalogue(session: Session) -> SeedReport:
    """Insert the catalogue if it is missing. Never updates or deletes."""
    catalogue = build_catalogue()

    created_categories = 0
    categories_by_slug: dict[str, Category] = {}
    for category_seed in catalogue.categories:
        existing = session.exec(
            select(Category).where(col(Category.slug) == category_seed.slug)
        ).first()
        if existing is not None:
            categories_by_slug[category_seed.slug] = existing
            continue
        category = Category(name=category_seed.name, slug=category_seed.slug)
        session.add(category)
        categories_by_slug[category_seed.slug] = category
        created_categories += 1
    session.flush()

    created_products = 0
    created_movements = 0
    for product_seed in catalogue.products:
        existing_product = session.exec(
            select(Product).where(col(Product.slug) == product_seed.slug)
        ).first()
        if existing_product is not None:
            continue

        product = Product(
            name=product_seed.name,
            slug=product_seed.slug,
            description=product_seed.description,
            price_cents=product_seed.price_cents,
            currency="EUR",
            stock_qty=product_seed.stock_qty,
            is_active=True,
            category_id=categories_by_slug[product_seed.category_slug].id,
        )
        session.add(product)
        session.flush()
        created_products += 1

        if product_seed.stock_qty > 0:
            session.add(
                StockMovement(
                    product_id=product.id,
                    delta=product_seed.stock_qty,
                    reason=OPENING_STOCK_REASON,
                )
            )
            created_movements += 1

    created_coupons = 0
    for spec in COUPONS:
        code = str(spec["code"])
        existing = session.exec(select(Coupon).where(col(Coupon.code) == code)).first()
        if existing is not None:
            continue
        session.add(
            Coupon(
                code=code,
                discount_type=str(spec["discount_type"]),
                percent_off=spec.get("percent_off"),  # type: ignore[arg-type]
                amount_off_cents=spec.get("amount_off_cents"),  # type: ignore[arg-type]
                max_uses=spec.get("max_uses"),  # type: ignore[arg-type]
            )
        )
        created_coupons += 1

    session.commit()

    return SeedReport(
        created_categories=created_categories,
        skipped_categories=len(catalogue.categories) - created_categories,
        created_products=created_products,
        skipped_products=len(catalogue.products) - created_products,
        created_movements=created_movements,
        created_coupons=created_coupons,
        skipped_coupons=len(COUPONS) - created_coupons,
    )


def main() -> int:
    database_url = str(settings.DATABASE_URL)
    if not is_disposable_database(database_url):
        print(  # noqa: T201 - CLI output, not application logging
            "seed: refusing to run: the target database is not disposable "
            "(its name must contain '_test_').",
            file=sys.stderr,
        )
        return 2

    with Session(engine) as session:
        report = seed_catalogue(session)

    print(  # noqa: T201 - CLI summary, not application logging
        "seed: "
        f"categories created={report.created_categories} "
        f"skipped={report.skipped_categories}; "
        f"products created={report.created_products} "
        f"skipped={report.skipped_products}; "
        f"movements created={report.created_movements}; "
        f"coupons created={report.created_coupons} "
        f"skipped={report.skipped_coupons}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
