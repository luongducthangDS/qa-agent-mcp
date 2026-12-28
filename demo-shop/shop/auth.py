"""Login with lockout: MAX_FAILS wrong passwords in a row lock the account LOCK_MINUTES."""
import hashlib
from datetime import timedelta

MAX_FAILS = 5
LOCK_MINUTES = 15


class AuthError(Exception):
    pass


class LockedError(AuthError):
    pass


def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()


USERS = {"test@shop.vn": hash_password("Secret123!")}


class Auth:
    def __init__(self):
        self.fails = {}
        self.locked_until = {}

    def login(self, email, password, now):
        email = email.strip().lower()
        until = self.locked_until.get(email)
        if until and now < until:
            raise LockedError(f"Tài khoản tạm khoá {LOCK_MINUTES} phút")
        if USERS.get(email) != hash_password(password):
            self.fails[email] = self.fails.get(email, 0) + 1
            if self.fails[email] >= MAX_FAILS:
                self.locked_until[email] = now + timedelta(minutes=LOCK_MINUTES)
                self.fails[email] = 0
            raise AuthError("Email hoặc mật khẩu không chính xác")
        self.fails[email] = 0
        return f"token-{email}"
