"""Shipping fee: free from FREE_FROM, flat fee otherwise."""
FREE_FROM = 500_000
FLAT_FEE = 30_000


def shipping_fee(amount):
    return 0 if amount >= FREE_FROM else FLAT_FEE
