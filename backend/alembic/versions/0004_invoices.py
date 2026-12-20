"""invoices to Remote

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-11 14:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "invoices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("reference", sa.String(80), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("reference", name="uq_invoices_reference"),
        sa.CheckConstraint("status IN ('draft','sent','paid')", name="ck_invoices_status"),
    )
    op.add_column("time_entries", sa.Column("invoice_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_entries_invoice", "time_entries", "invoices", ["invoice_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_entries_invoice", "time_entries", ["invoice_id"])


def downgrade() -> None:
    op.drop_index("ix_entries_invoice", table_name="time_entries")
    op.drop_constraint("fk_entries_invoice", "time_entries", type_="foreignkey")
    op.drop_column("time_entries", "invoice_id")
    op.drop_table("invoices")
