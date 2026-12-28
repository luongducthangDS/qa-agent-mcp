import pytest

from shop.catalog import NotFound, get_product, in_stock, reserve


def test_get_product_returns_price():
    assert get_product("P1")["price"] == 150_000


def test_get_unknown_product_raises():
    with pytest.raises(NotFound):
        get_product("NOPE")


def test_in_stock_exact_quantity():
    assert in_stock("P2", 3) and not in_stock("P2", 4)


def test_reserve_decrements_stock():
    reserve("P1", 4)
    assert get_product("P1")["stock"] == 6


def test_reserve_more_than_stock_raises():
    with pytest.raises(NotFound):
        reserve("P2", 4)
