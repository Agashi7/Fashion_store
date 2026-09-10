"""Master Plan WP17 "SEO fields wired" — meta_title/meta_description were
already accepted as input on categories and products (WP04) but never
surfaced back out through CategoryOut or ProductAdminOut: an admin could
set them but never see the current value when editing. Fixed as part of
WP17; these tests pin the fix.
"""
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, CategoryUpdateIn, ProductCreateIn, VariantIn


def test_category_tree_exposes_seo_fields(db_session):
    product_service.create_category(
        db_session,
        CategoryCreateIn(
            name="Sarees", slug="sarees-seo", meta_title="Buy Sarees Online", meta_description="Best sarees in Kovilpatti",
        ),
    )
    tree = product_service.get_category_tree(db_session)
    node = next(c for c in tree if c.slug == "sarees-seo")
    assert node.meta_title == "Buy Sarees Online"
    assert node.meta_description == "Best sarees in Kovilpatti"


def test_category_update_seo_fields_round_trip(db_session):
    category = product_service.create_category(db_session, CategoryCreateIn(name="Kurtis", slug="kurtis-seo"))
    updated = product_service.update_category(
        db_session, category.id, CategoryUpdateIn(meta_title="Kurtis Collection", meta_description="Shop kurtis")
    )
    assert updated.meta_title == "Kurtis Collection"
    assert updated.meta_description == "Shop kurtis"


def test_product_admin_out_exposes_seo_fields(db_session):
    category = product_service.create_category(db_session, CategoryCreateIn(name="Cat-seo", slug="cat-seo-p"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Silk Saree", slug="silk-saree-seo", category_id=category.id, base_price=2000,
            meta_title="Silk Saree - Best Price", meta_description="Handwoven silk saree",
            variants=[VariantIn(size="M", color="Red", sku="SKU-SEO-1", price=2000, stock_qty=1)],
        ),
    )
    admin_out = product_service.to_admin_out(product_service.get_product_or_404(db_session, product.id))
    assert admin_out.meta_title == "Silk Saree - Best Price"
    assert admin_out.meta_description == "Handwoven silk saree"
