from datetime import date

import pytest

from shop.discount import DiscountError, apply_discount, validate_code

TODAY = date(2026, 11, 11)


def test_sale10_percent():
    assert apply_discount(300_000, "SALE10", TODAY) == 30_000


def test_code_is_case_insensitive_and_trimmed():
    assert apply_discount(300_000, "  sale10 ", TODAY) == 30_000


def test_discount_capped_at_max_off():
    assert apply_discount(5_000_000, "VIP50", TODAY) == 500_000


def test_min_order_boundary_exact():
    assert apply_discount(200_000, "SALE10", TODAY) == 20_000


def test_below_min_order_rejected():
    with pytest.raises(DiscountError):
        apply_discount(199_999, "SALE10", TODAY)


@pytest.mark.parametrize("code", ["", "   "])
def test_empty_code_rejected(code):
    with pytest.raises(DiscountError, match="trống"):
        validate_code(code, TODAY)


def test_unknown_code_rejected():
    with pytest.raises(DiscountError, match="không tồn tại"):
        validate_code("FAKE", TODAY)


def test_expired_code_rejected():
    with pytest.raises(DiscountError, match="hết hạn"):
        validate_code("OLD5", TODAY)
