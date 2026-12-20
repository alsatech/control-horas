"""monthly pay and payments pin

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-10 15:12:42.544434
"""
from alembic import op
import sqlalchemy as sa


revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("monthly_pay_mxn", sa.Numeric(10, 2), nullable=True))
    op.add_column("users", sa.Column("pay_start_date", sa.Date(), nullable=True))
    op.add_column("users", sa.Column("payments_pin_hash", sa.String(255), nullable=True))
    op.add_column("users", sa.Column("pin_failed_attempts", sa.Integer(), server_default="0", nullable=False))
    op.add_column("users", sa.Column("pin_locked_until", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint("ck_users_monthly_pay", "users", "monthly_pay_mxn IS NULL OR monthly_pay_mxn >= 0")
    op.create_check_constraint("ck_users_pin_attempts", "users", "pin_failed_attempts >= 0")
    # Hourly cost is replaced by a fixed net monthly pay (its CHECK goes with the column).
    op.drop_column("users", "cost_rate_mxn")


def downgrade() -> None:
    op.add_column("users", sa.Column("cost_rate_mxn", sa.Numeric(10, 2), nullable=True))
    op.create_check_constraint("ck_users_cost_rate", "users", "cost_rate_mxn IS NULL OR cost_rate_mxn >= 0")
    op.drop_constraint("ck_users_pin_attempts", "users", type_="check")
    op.drop_constraint("ck_users_monthly_pay", "users", type_="check")
    op.drop_column("users", "pin_locked_until")
    op.drop_column("users", "pin_failed_attempts")
    op.drop_column("users", "payments_pin_hash")
    op.drop_column("users", "pay_start_date")
    op.drop_column("users", "monthly_pay_mxn")
