"""payment settings with tax rate

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-11 18:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "payment_settings",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("tax_rate", sa.Numeric(5, 4), server_default="0.12", nullable=False),
        sa.CheckConstraint("id = 1", name="ck_payment_settings_single_row"),
        sa.CheckConstraint("tax_rate >= 0 AND tax_rate <= 1", name="ck_payment_settings_tax_rate"),
    )
    op.execute("INSERT INTO payment_settings (id) VALUES (1)")


def downgrade() -> None:
    op.drop_table("payment_settings")
