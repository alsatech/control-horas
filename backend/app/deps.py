from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .db import get_db
from .models import User
from .security import decode_payments_token, decode_token

bearer = HTTPBearer(auto_error=False)


def current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    unauthorized = HTTPException(status.HTTP_401_UNAUTHORIZED, "Sesión inválida o expirada")
    if creds is None:
        raise unauthorized
    user_id = decode_token(creds.credentials)
    if user_id is None:
        raise unauthorized
    # Role and active flag are always read from the DB, never trusted from the token.
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise unauthorized
    return user


def require_roles(*roles: str):
    def checker(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "No tienes permiso para esto")
        return user

    return checker


superadmin_only = require_roles("superadmin")


def payments_unlocked(
    x_payments_token: str | None = Header(default=None),
    user: User = Depends(superadmin_only),
) -> User:
    """Superadmin AND a fresh PIN unlock (X-Payments-Token, valid 10 min) for the same user."""
    if not x_payments_token or decode_payments_token(x_payments_token) != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Ingresa tu PIN para ver pagos")
    return user
