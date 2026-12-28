from shop.shipping import shipping_fee


def test_shipping_flat_fee_below_threshold():
    assert shipping_fee(499_999) == 30_000


def test_shipping_free_at_threshold():
    assert shipping_fee(500_000) == 0


def test_shipping_free_above_threshold():
    assert shipping_fee(2_000_000) == 0
