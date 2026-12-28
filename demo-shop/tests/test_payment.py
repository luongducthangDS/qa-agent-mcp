import pytest

from shop.payment import PaymentError, charge, luhn

from tests.conftest import CARD_DECLINED, CARD_OK


def test_luhn_valid_card():
    assert luhn(CARD_OK)


@pytest.mark.parametrize("card", ["4111111111111112", "1234", "4111-1111-1111-1111", ""])
def test_luhn_invalid_card(card):
    assert not luhn(card)


def test_charge_returns_transaction():
    assert charge(100_000, CARD_OK) == "txn_1111_100000"


@pytest.mark.parametrize("amount", [0, -5, 50_000_001])
def test_charge_invalid_amount(amount):
    with pytest.raises(PaymentError, match="Số tiền"):
        charge(amount, CARD_OK)


def test_charge_max_amount_allowed():
    assert charge(50_000_000, CARD_OK).startswith("txn_")


def test_charge_declined_card():
    with pytest.raises(PaymentError, match="từ chối"):
        charge(100_000, CARD_DECLINED)
