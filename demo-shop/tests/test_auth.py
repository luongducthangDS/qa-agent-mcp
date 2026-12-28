from datetime import datetime, timedelta

import pytest

from shop.auth import Auth, AuthError, LockedError

NOW = datetime(2026, 11, 11, 9, 0)


def test_login_ok():
    assert Auth().login("test@shop.vn", "Secret123!", NOW) == "token-test@shop.vn"


def test_login_email_case_insensitive():
    assert Auth().login(" TEST@shop.vn ", "Secret123!", NOW)


def test_login_wrong_password():
    with pytest.raises(AuthError):
        Auth().login("test@shop.vn", "wrong", NOW)


def test_four_failures_do_not_lock():
    auth = Auth()
    for _ in range(4):
        with pytest.raises(AuthError):
            auth.login("test@shop.vn", "wrong", NOW)
    assert auth.login("test@shop.vn", "Secret123!", NOW)


def test_five_failures_lock_account():
    auth = Auth()
    for _ in range(5):
        with pytest.raises(AuthError):
            auth.login("test@shop.vn", "wrong", NOW)
    with pytest.raises(LockedError):
        auth.login("test@shop.vn", "Secret123!", NOW + timedelta(minutes=14))


def test_lock_expires_after_15_minutes():
    auth = Auth()
    for _ in range(5):
        with pytest.raises(AuthError):
            auth.login("test@shop.vn", "wrong", NOW)
    assert auth.login("test@shop.vn", "Secret123!", NOW + timedelta(minutes=15))
