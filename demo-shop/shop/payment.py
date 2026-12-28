"""Fake card gateway: Luhn check, amount limits, a decline test card."""
MAX_AMOUNT = 50_000_000
DECLINED_SUFFIX = "0002"


class PaymentError(ValueError):
    pass


def luhn(card):
    raw = card.replace(" ", "")
    if len(raw) < 12 or not raw.isdigit():
        return False
    total = 0
    for i, d in enumerate(int(c) for c in reversed(raw)):
        if i % 2:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
    return total % 10 == 0


def charge(amount, card):
    if amount <= 0 or amount > MAX_AMOUNT:
        raise PaymentError("Số tiền thanh toán không hợp lệ")
    if not luhn(card):
        raise PaymentError("Số thẻ không hợp lệ")
    if card.replace(" ", "").endswith(DECLINED_SUFFIX):
        raise PaymentError("Thẻ bị từ chối")
    return f"txn_{card[-4:]}_{amount}"
