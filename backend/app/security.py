from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from .config import get_settings

ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


# Used so a login for an unknown email costs the same time as a wrong password.
DUMMY_HASH = hash_password("not-a-real-password")


PAYMENTS_UNLOCK_MINUTES = 10


def _encode(user_id: int, scope: str, ttl: timedelta) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user_id), "scope": scope, "iat": now, "exp": now + ttl}
    return jwt.encode(payload, get_settings().JWT_SECRET, algorithm=ALGORITHM)


def _decode(token: str, scope: str) -> int | None:
    try:
        payload = jwt.decode(token, get_settings().JWT_SECRET, algorithms=[ALGORITHM])
        # A token is only valid for the scope it was issued for.
        if payload.get("scope") != scope:
            return None
        return int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


def create_token(user_id: int) -> str:
    return _encode(user_id, "session", timedelta(hours=get_settings().JWT_EXPIRE_HOURS))


def decode_token(token: str) -> int | None:
    return _decode(token, "session")


def create_payments_token(user_id: int) -> str:
    return _encode(user_id, "payments", timedelta(minutes=PAYMENTS_UNLOCK_MINUTES))


def decode_payments_token(token: str) -> int | None:
    return _decode(token, "payments")
