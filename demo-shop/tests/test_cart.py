import pytest

from shop.cart import CartError


def test_add_item(cart):
    cart.add("P1", 2)
    assert cart.items == {"P1": 2}


def test_add_same_item_accumulates(cart):
    cart.add("P1", 2)
    cart.add("P1", 3)
    assert cart.items["P1"] == 5


@pytest.mark.parametrize("qty", [0, -1, 100])
def test_add_invalid_quantity_rejected(cart, qty):
    with pytest.raises(CartError):
        cart.add("P1", qty)


def test_add_out_of_stock_rejected(cart):
    with pytest.raises(CartError):
        cart.add("P3", 1)


def test_add_more_than_stock_rejected(cart):
    with pytest.raises(CartError):
        cart.add("P2", 4)


def test_remove_item(cart):
    cart.add("P1")
    cart.remove("P1")
    assert cart.items == {}


def test_remove_missing_item_raises(cart):
    with pytest.raises(CartError):
        cart.remove("P1")


def test_subtotal(cart):
    cart.add("P1", 2)
    cart.add("P2", 1)
    assert cart.subtotal() == 1_500_000
