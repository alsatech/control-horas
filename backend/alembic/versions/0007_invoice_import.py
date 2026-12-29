"""invoice rate and hours generated from an invoice

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-29 12:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Null = bill at each person's own rate (invoices created by hand).
    op.add_column("invoices", sa.Column("rate_usd", sa.Numeric(8, 2), nullable=True))
    op.add_column(
        "time_entries",
        sa.Column("from_invoice", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("time_entries", "from_invoice")
    op.drop_column("invoices", "rate_usd")
