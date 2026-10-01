"""F72 — product image delete endpoint, category Tamil fields read-back
and `lang` localization."""
from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.modules.products import service as product_service
from app.modules.products.models import ProductImage
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.staff.models import Staff, StaffRole


def _headers(db_session, phone="+919555600001"):
    staff = Staff(name="S", phone=phone, password_hash=hash_password("x"), role=StaffRole.STAFF)
    db_session.add(staff)
    db_session.commit()
    token = create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role="staff")
    return {"Authorization": f"Bearer {token}"}


def _product(db_session, slug):
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"C-{slug}", slug=f"c-{slug}"))
    return product_service.create_product(
        db_session,
        ProductCreateIn(
            name=f"P {slug}", slug=slug, category_id=category.id, base_price=100,
            variants=[VariantIn(size="M", color="Red", sku=f"SKU-{slug}", price=100, stock_qty=1)],
        ),
    )


def test_delete_image_removes_it_and_promotes_next_primary(client, db_session):
    product = _product(db_session, "imgdel")
    first = product_service.add_image(db_session, product.id, url="https://x/1.jpg", is_primary=True)
    second = product_service.add_image(db_session, product.id, url="https://x/2.jpg")
    db_session.commit()
    first_id, second_id = first.id, second.id

    resp = client.delete(f"/api/v1/products/admin/{product.id}/images/{first_id}", headers=_headers(db_session))
    assert resp.status_code == 204, resp.text

    db_session.expire_all()
    assert db_session.get(ProductImage, first_id) is None
    remaining = db_session.get(ProductImage, second_id)
    assert remaining is not None and remaining.is_primary is True


def test_delete_image_of_another_product_is_404(client, db_session):
    a = _product(db_session, "imga")
    b = _product(db_session, "imgb")
    image = product_service.add_image(db_session, a.id, url="https://x/a.jpg", is_primary=True)
    db_session.commit()
    image_id = image.id

    resp = client.delete(f"/api/v1/products/admin/{b.id}/images/{image_id}", headers=_headers(db_session))
    assert resp.status_code == 404
    db_session.expire_all()
    assert db_session.get(ProductImage, image_id) is not None


def test_delete_image_requires_staff(client, db_session):
    product = _product(db_session, "imgauth")
    image = product_service.add_image(db_session, product.id, url="https://x/z.jpg")
    db_session.commit()
    resp = client.delete(f"/api/v1/products/admin/{product.id}/images/{image.id}")
    assert resp.status_code in (401, 403)


def test_category_tamil_fields_are_read_back_and_localized(client, db_session):
    headers = _headers(db_session, "+919555600002")
    resp = client.post(
        "/api/v1/categories",
        json={"name": "Sarees", "name_ta": "புடவைகள்", "slug": "sarees-ta", "description": "Silk",
              "description_ta": "பட்டு"},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["name_ta"] == "புடவைகள்" and resp.json()["description_ta"] == "பட்டு"

    tree_ta = client.get("/api/v1/categories/tree?lang=ta").json()
    node = next(n for n in tree_ta if n["slug"] == "sarees-ta")
    assert node["name"] == "புடவைகள்" and node["description"] == "பட்டு"
    tree_en = client.get("/api/v1/categories/tree").json()
    assert next(n for n in tree_en if n["slug"] == "sarees-ta")["name"] == "Sarees"


def test_category_tree_falls_back_to_english_when_tamil_missing(client, db_session):
    headers = _headers(db_session, "+919555600003")
    client.post("/api/v1/categories", json={"name": "Lehengas", "slug": "lehengas-fb"}, headers=headers)
    node = next(n for n in client.get("/api/v1/categories/tree?lang=ta").json() if n["slug"] == "lehengas-fb")
    assert node["name"] == "Lehengas"


def test_listing_and_search_names_are_localized_per_product_with_english_fallback(client, db_session):
    """F78 — the storefront's Tamil UI needs Tamil product names in the listing
    and search results too, not only on the detail page."""
    with_tamil = _product(db_session, "tamil-one")
    without_tamil = _product(db_session, "no-tamil")
    with_tamil.name = "Silk Saree tamil-one"
    with_tamil.name_ta = "பட்டுப் புடவை"
    without_tamil.name = "Silk Saree no-tamil"
    db_session.commit()

    def names(path, params=None):
        body = client.get(path, params=params).json()
        items = body["items"] if "items" in body else body["results"]
        return {i["slug"]: i["name"] for i in items}

    # English (default) is untouched
    assert names("/api/v1/products")["tamil-one"] == "Silk Saree tamil-one"

    ta = names("/api/v1/products", {"lang": "ta"})
    assert ta["tamil-one"] == "பட்டுப் புடவை"
    assert ta["no-tamil"] == "Silk Saree no-tamil"  # falls back, never blank

    found = names("/api/v1/search", {"q": "Silk Saree", "lang": "ta"})
    assert found["tamil-one"] == "பட்டுப் புடவை"
    assert found["no-tamil"] == "Silk Saree no-tamil"

    # the shared cache must not leak one language into the other
    assert names("/api/v1/products")["tamil-one"] == "Silk Saree tamil-one"


def test_listing_rejects_an_unknown_language(client):
    assert client.get("/api/v1/products", params={"lang": "fr"}).status_code == 422
