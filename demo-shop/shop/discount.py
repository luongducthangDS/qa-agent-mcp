"""Discount codes: percent off, minimum order, cap, expiry."""
from datetime import date


class DiscountError(ValueError):
    pass


CODES = {
    "SALE10": {"percent": 10, "min_order": 200_000, "max_off": 100_000, "expires": date(2099, 12, 31)},
    "VIP50": {"percent": 50, "min_order": 1_000_000, "max_off": 500_000, "expires": date(2099, 12, 31)},
    "OLD5": {"percent": 5, "min_order": 0, "max_off": 50_000, "expires": date(2020, 1, 1)},
}


def validate_code(code, today=None):
    if not code or not code.strip():
        raise DiscountError("Mã giảm giá trống")
    rule = CODES.get(code.strip().upper())
    if rule is None:
        raise DiscountError("Mã giảm giá không tồn tại")
    if (today or date.today()) > rule["expires"]:
        raise DiscountError("Mã giảm giá đã hết hạn")
    return rule


def apply_discount(subtotal, code, today=None):
    rule = validate_code(code, today)
    if subtotal < rule["min_order"]:
        raise DiscountError("Đơn hàng chưa đạt giá trị tối thiểu")
    return min(subtotal * rule["percent"] // 100, rule["max_off"])
