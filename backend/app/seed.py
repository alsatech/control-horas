"""Create the superadmin and starter projects. Safe to run more than once.

Usage:
    SEED_ADMIN_EMAIL=... SEED_ADMIN_PASSWORD=... SEED_ADMIN_NAME="Alfredo" python -m app.seed
"""

import os
import sys
from decimal import Decimal

from sqlalchemy import func, select

from .db import get_db
from .models import Project, User
from .security import hash_password

DEFAULT_PROJECTS = ["SAGE", "SAGE Portal Automation", "SAGE Trainer", "SAGE Brain", "4DX Scoreboard"]


def main() -> None:
    email = os.getenv("SEED_ADMIN_EMAIL", "").strip().lower()
    password = os.getenv("SEED_ADMIN_PASSWORD", "")
    name = os.getenv("SEED_ADMIN_NAME", "Admin").strip()
    if not email or len(password) < 10:
        sys.exit("Define SEED_ADMIN_EMAIL y SEED_ADMIN_PASSWORD (mínimo 10 caracteres)")

    db = next(get_db())
    if db.scalar(select(User).where(func.lower(User.email) == email)) is None:
        db.add(User(email=email, name=name, password_hash=hash_password(password), role="superadmin",
                    weekly_target_hours=Decimal(30), bill_rate_usd=Decimal(15)))
        print(f"Superadmin creado: {email}")
    else:
        print(f"Superadmin ya existe: {email}")

    existing = {n.lower() for n in db.scalars(select(Project.name))}
    for p in DEFAULT_PROJECTS:
        if p.lower() not in existing:
            db.add(Project(name=p))
            print(f"Proyecto creado: {p}")
    db.commit()


if __name__ == "__main__":
    main()
