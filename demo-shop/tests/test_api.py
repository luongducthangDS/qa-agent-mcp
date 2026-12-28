from tests.conftest import CARD_DECLINED, CARD_OK


def test_api_login_ok(client):
    r = client.post("/login", json={"email": "test@shop.vn", "password": "Secret123!"})
    assert r.status_code == 200 and r.json()["token"]


def test_api_login_wrong_password_401(client):
    r = client.post("/login", json={"email": "test@shop.vn", "password": "x"})
    assert r.status_code == 401


def test_api_add_item_and_view_cart(client):
    assert client.post("/cart/items", json={"pid": "P1", "qty": 2}).status_code == 200
    assert client.get("/cart").json() == {"items": {"P1": 2}, "subtotal": 300_000}


def test_api_add_unknown_product_404(client):
    assert client.post("/cart/items", json={"pid": "NOPE"}).status_code == 404


def test_api_checkout_ok(client):
    client.post("/cart/items", json={"pid": "P2", "qty": 1})
    r = client.post("/checkout", json={"card": CARD_OK, "code": "SALE10"})
    assert r.status_code == 200 and r.json()["total"] == 1_100_000


def test_api_checkout_empty_code_400(client):
    client.post("/cart/items", json={"pid": "P1", "qty": 1})
    assert client.post("/checkout", json={"card": CARD_OK, "code": ""}).status_code == 400


def test_api_checkout_declined_402(client):
    client.post("/cart/items", json={"pid": "P1", "qty": 1})
    assert client.post("/checkout", json={"card": CARD_DECLINED}).status_code == 402
