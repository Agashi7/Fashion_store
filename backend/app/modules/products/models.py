"""Product Catalog & Discovery — Reconciled Spec Module 1.

Column set follows the Reconciled Spec's consolidated "Catalog" schema
table exactly (categories, products, product_images, product_variants) —
see comments below for the two additions this module needs beyond that
table, made the same way the spec itself closes schema gaps in its
Resolution Notes §5 (a documented addition, not a silent one):

- `product_secondary_categories`: the consolidated schema table only lists
  a single `products.category_id`, but Module 1.1 explicitly requires a
  product to sit in a primary category *and* an optional secondary/
  cross-listed one ("a kids' festive kurta under both 'Kids' and 'Ethnic
  Wear'") — WP04-T15's done-when is literally "a product can sit in two
  categories". A single FK cannot represent that; an association table is
  the minimal addition that does.
- `products.fabric` / `products.tags`: Module 1.3's filter list and 1.5's
  autocomplete both name "fabric" and "tags" as first-class fields, but
  the consolidated schema table doesn't carry dedicated columns for
  either (fabric is only mentioned in the description-level "fabric
  composition" text). Without a real column, the fabric filter (1.3) and
  tag-based autocomplete (1.5) cannot be implemented at all.
"""
import enum

from sqlalchemy import Boolean, Column, Enum, ForeignKey, Integer, Numeric, String, Table, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import UUID_LENGTH, TimestampMixin, UUIDPKMixin


class OutOfStockBehavior(str, enum.Enum):
    AUTO_HIDE = "auto_hide"
    NOTIFY_ME = "notify_me"


product_secondary_categories = Table(
    "product_secondary_categories",
    Base.metadata,
    Column("product_id", String(UUID_LENGTH), ForeignKey("products.id"), primary_key=True),
    Column("category_id", String(UUID_LENGTH), ForeignKey("categories.id"), primary_key=True),
)


class Category(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "categories"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    name_ta: Mapped[str | None] = mapped_column(String(200), nullable=True)
    slug: Mapped[str] = mapped_column(String(220), unique=True, index=True, nullable=False)
    parent_id: Mapped[str | None] = mapped_column(
        String(UUID_LENGTH), ForeignKey("categories.id"), nullable=True, index=True
    )

    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    description_ta: Mapped[str | None] = mapped_column(Text, nullable=True)
    banner_image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    meta_title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    meta_description: Mapped[str | None] = mapped_column(String(300), nullable=True)

    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Adjacency-list self-reference: `remote_side=[id]` belongs on the
    # many-to-one ("parent") side, marking `id` as the far/one side of the
    # FK relative to the many rows pointing at it via `parent_id`. Putting
    # it on `children` instead (as an earlier version of this file did)
    # inverts the relationship silently — `.children` resolves as a
    # scalar/None rather than a list, with no error until something reads
    # it expecting a collection.
    parent: Mapped["Category | None"] = relationship(
        "Category", remote_side="Category.id", back_populates="children"
    )
    children: Mapped[list["Category"]] = relationship("Category", back_populates="parent")


class Product(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "products"

    name: Mapped[str] = mapped_column(String(300), nullable=False)
    name_ta: Mapped[str | None] = mapped_column(String(300), nullable=True)
    slug: Mapped[str] = mapped_column(String(330), unique=True, index=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    description_ta: Mapped[str | None] = mapped_column(Text, nullable=True)

    category_id: Mapped[str] = mapped_column(
        String(UUID_LENGTH), ForeignKey("categories.id"), nullable=False, index=True
    )
    secondary_categories: Mapped[list[Category]] = relationship(
        "Category", secondary=product_secondary_categories
    )

    # Reference/MRP price. A variant's own `price` is what's actually
    # charged (Module 1.2's "optional price override"); when a variant's
    # price is lower than this, the difference is the discount shown on
    # the PDP (Module 1.6's "MRP with strike-through and discount %").
    base_price: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)

    fabric: Mapped[str | None] = mapped_column(String(200), nullable=True, index=True)
    tags: Mapped[str | None] = mapped_column(String(500), nullable=True)  # comma-separated

    size_chart_cm_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    size_chart_in_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    care_instructions: Mapped[str | None] = mapped_column(Text, nullable=True)

    meta_title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    meta_description: Mapped[str | None] = mapped_column(String(300), nullable=True)

    # Module 1.6 low-stock messaging; the fuller threshold/hide-vs-notify
    # workflow (9.3) is WP10 — this column already exists so that
    # migration doesn't have to touch products a second time.
    low_stock_threshold: Mapped[int] = mapped_column(Integer, default=5, nullable=False)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    variants: Mapped[list["ProductVariant"]] = relationship(
        "ProductVariant", back_populates="product", cascade="all, delete-orphan"
    )
    images: Mapped[list["ProductImage"]] = relationship(
        "ProductImage", back_populates="product", cascade="all, delete-orphan", order_by="ProductImage.sort_order"
    )


class ProductVariant(UUIDPKMixin, Base):
    __tablename__ = "product_variants"

    product_id: Mapped[str] = mapped_column(
        String(UUID_LENGTH), ForeignKey("products.id"), nullable=False, index=True
    )
    size: Mapped[str] = mapped_column(String(20), nullable=False)
    color: Mapped[str] = mapped_column(String(50), nullable=False)
    sku: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    barcode: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)  # WP10 workflow

    price: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    stock_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    out_of_stock_behavior: Mapped[OutOfStockBehavior] = mapped_column(
        Enum(OutOfStockBehavior, native_enum=False), default=OutOfStockBehavior.AUTO_HIDE, nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    product: Mapped[Product] = relationship("Product", back_populates="variants")


class ProductImage(UUIDPKMixin, Base):
    __tablename__ = "product_images"

    product_id: Mapped[str] = mapped_column(
        String(UUID_LENGTH), ForeignKey("products.id"), nullable=False, index=True
    )
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    product: Mapped[Product] = relationship("Product", back_populates="images")
