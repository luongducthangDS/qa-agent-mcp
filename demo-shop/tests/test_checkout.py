from datetime import date

import pytest

from shop.catalog import get_product
from shop.checkout import CheckoutError, checkout
from shop.discount import DiscountError
from shop.payment import PaymentError

from tests.conftest import CARD_DECLINED, CARD_OK

TODAY = date(2026, 11, 11)


def test_checkout_small_order_pays_shipping(cart):
    cart.add("P1", 1)
    r = checkout(cart, CARD_OK, today=TODAY)
    assert (r["subtotal"], r["shipping"], r["total"]) == (150_000, 30_000, 180_000)


def test_checkout_with_discount_and_free_shipping(cart):
    cart.add("P2", 1)
    r = checkout(cart, CARD_OK, "SALE10", TODAY)
    assert (r["discount"], r["shipping"], r["total"]) == (100_000, 0, 1_100_000)


def test_checkout_shipping_on_discounted_amount(cart):
    cart.add("P1", 4)
    r = checkout(cart, CARD_OK, "SALE10", TODAY)
    assert (r["discount"], r["shipping"], r["total"]) == (60_000, 0, 540_000)


def test_checkout_reserves_stock_and_empties_cart(cart):
    cart.add("P2", 2)
    checkout(cart, CARD_OK, today=TODAY)
    assert get_product("P2")["stock"] == 1 and cart.items == {}


def test_checkout_empty_cart_rejected(cart):
    with pytest.raises(CheckoutError):
        checkout(cart, CARD_OK, today=TODAY)


def test_checkout_empty_code_rejected(cart):
    cart.add("P1", 1)
    with pytest.raises(DiscountError):
        checkout(cart, CARD_OK, "", TODAY)


def test_checkout_declined_card_keeps_cart(cart):
    cart.add("P1", 1)
    with pytest.raises(PaymentError):
        checkout(cart, CARD_DECLINED, today=TODAY)
    assert cart.items == {"P1": 1} and get_product("P1")["stock"] == 10
