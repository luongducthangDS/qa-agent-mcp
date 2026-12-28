import pytest
from fastapi.testclient import TestClient

from shop import api
from shop.auth import Auth
from shop.cart import Cart
from shop.catalog import reset

CARD_OK = "4111111111111111"
CARD_DECLINED = "4000000000000002"


@pytest.fixture(autouse=True)
def fresh_catalog():
    reset()


@pytest.fixture
def cart():
    return Cart()


@pytest.fixture
def client():
    api.state["cart"] = Cart()
    api.state["auth"] = Auth()
    return TestClient(api.app)
