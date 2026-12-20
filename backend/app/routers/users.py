from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import superadmin_only
from ..models import User
from ..schemas import UserAdmin, UserCreate, UserUpdate
from ..security import hash_password

router = APIRouter(prefix="/api/users", tags=["users"])


@router.get("", response_model=list[UserAdmin])
def list_users(db: Session = Depends(get_db), _: User = Depends(superadmin_only)):
    return db.scalars(select(User).order_by(User.name)).all()


@router.post("", response_model=UserAdmin, status_code=201)
def create_user(body: UserCreate, db: Session = Depends(get_db), _: User = Depends(superadmin_only)):
    if db.scalar(select(User.id).where(func.lower(User.email) == body.email.lower())):
        raise HTTPException(409, "Ya existe un usuario con ese correo")
    user = User(
        email=body.email.lower(),
        name=body.name.strip(),
        password_hash=hash_password(body.password),
        role=body.role,
        weekly_target_hours=body.weekly_target_hours,
    )
    db.add(user)
    db.commit()
    return user


@router.patch("/{user_id}", response_model=UserAdmin)
def update_user(
    user_id: int,
    body: UserUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(superadmin_only),
):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "Usuario no encontrado")
    data = body.model_dump(exclude_unset=True)
    if user.role == "superadmin" and ("role" in data or data.get("is_active") is False):
        raise HTTPException(422, "El superadmin no se puede desactivar ni cambiar de rol")
    if "password" in data:
        user.password_hash = hash_password(data.pop("password"))
    if "name" in data:
        data["name"] = data["name"].strip()
    for field, value in data.items():
        setattr(user, field, value)
    db.commit()
    return user
