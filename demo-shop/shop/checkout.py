"""Checkout: subtotal - discount + shipping, charge card, reserve stock, empty cart."""
from shop.catalog import reserve
from shop.discount import apply_discount
from shop.payment import charge
from shop.shipping import shipping_fee


class CheckoutError(ValueError):
    pass


def checkout(cart, card, code=None, today=None):
    if not cart.items:
        raise CheckoutError("Giỏ hàng trống")
    subtotal = cart.subtotal()
    discount = apply_discount(subtotal, code, today) if code is not None else 0
    shipping = shipping_fee(subtotal - discount)
    total = subtotal - discount + shipping
    txn = charge(total, card)
    for pid, qty in cart.items.items():
        reserve(pid, qty)
    cart.items.clear()
    return {"subtotal": subtotal, "discount": discount, "shipping": shipping, "total": total, "txn": txn}
