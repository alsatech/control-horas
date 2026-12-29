import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    Uuid,
    false,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

ROLES = ("superadmin", "member", "viewer")
STATUSES = ("pending", "approved", "rejected")
INVOICE_STATUSES = ("draft", "sent", "paid")
DEFAULT_TAX_RATE = Decimal("0.12")


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('superadmin','member','viewer')", name="ck_users_role"),
        CheckConstraint("weekly_target_hours >= 0 AND weekly_target_hours <= 80", name="ck_users_target"),
        CheckConstraint("bill_rate_usd IS NULL OR bill_rate_usd >= 0", name="ck_users_bill_rate"),
        CheckConstraint("monthly_pay_mxn IS NULL OR monthly_pay_mxn >= 0", name="ck_users_monthly_pay"),
        CheckConstraint("pin_failed_attempts >= 0", name="ck_users_pin_attempts"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="member")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    weekly_target_hours: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=30)
    # --- Sensitive: only readable through /api/payments (superadmin + PIN) ---
    # What TFA pays per hour for this person (USD).
    bill_rate_usd: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    # Fixed net monthly pay you give this person (MXN). Null = no payout (yourself).
    monthly_pay_mxn: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    # First day the monthly pay counts from (null = no start limit).
    pay_start_date: Mapped[date | None] = mapped_column(Date)
    # Payments PIN (bcrypt hash) and brute-force lockout.
    payments_pin_hash: Mapped[str | None] = mapped_column(String(255))
    pin_failed_attempts: Mapped[int] = mapped_column(nullable=False, default=0, server_default="0")
    pin_locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class PaymentSettings(Base):
    """Global money settings (single row, id = 1). Only readable through /api/payments."""

    __tablename__ = "payment_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_payment_settings_single_row"),
        CheckConstraint("tax_rate >= 0 AND tax_rate <= 1", name="ck_payment_settings_tax_rate"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    # Fraction of the total received that goes to taxes (0.12 = 12 %).
    tax_rate: Mapped[Decimal] = mapped_column(
        Numeric(5, 4), nullable=False, default=DEFAULT_TAX_RATE, server_default=str(DEFAULT_TAX_RATE)
    )


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class TimeEntry(Base):
    __tablename__ = "time_entries"
    __table_args__ = (
        CheckConstraint("hours > 0 AND hours <= 24", name="ck_entries_hours"),
        CheckConstraint("status IN ('pending','approved','rejected')", name="ck_entries_status"),
        Index("ix_entries_user_date", "user_id", "work_date"),
        Index("ix_entries_status_date", "status", "work_date"),
        Index("ix_entries_project", "project_id"),
        Index("ix_entries_batch", "batch_id"),
        Index("ix_entries_invoice", "invoice_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False)
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    hours: Mapped[Decimal] = mapped_column(Numeric(4, 2), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # "owner/name" on GitHub and the full commit hash that backs these hours.
    repo: Mapped[str | None] = mapped_column(String(200))
    commit_sha: Mapped[str | None] = mapped_column(String(40))
    # Entries created together from a date range share a batch_id.
    batch_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    # Set when the entry is included in an invoice to Remote; an entry belongs to at most one.
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id", ondelete="SET NULL"))
    # Created by importing an invoice PDF: deleted together with that invoice.
    from_invoice: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="pending")
    reviewed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    user: Mapped[User] = relationship(foreign_keys=[user_id], lazy="joined")
    project: Mapped[Project] = relationship(lazy="joined")


class Invoice(Base):
    """An invoice sent to Remote for a set of approved hours."""

    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint("status IN ('draft','sent','paid')", name="ck_invoices_status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="draft")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # USD/h printed on the invoice. Sensitive: only used by /api/payments.
    rate_usd: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
