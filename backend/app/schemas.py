import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

Role = Literal["superadmin", "member", "viewer"]
# Superadmin is created only by the seed script; it can never be assigned through the API.
AssignableRole = Literal["member", "viewer"]
Status = Literal["pending", "approved", "rejected"]
Hours = Field(gt=0, le=24, max_digits=4, decimal_places=2)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class UserPublic(BaseModel):
    """What any logged-in user may see about a user (no rates)."""

    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    name: str
    role: Role
    is_active: bool
    weekly_target_hours: Decimal


class UserAdmin(UserPublic):
    created_at: datetime


class TokenOut(BaseModel):
    access_token: str
    user: UserPublic


class UserCreate(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=10, max_length=200)
    role: AssignableRole = "member"
    weekly_target_hours: Decimal = Field(default=Decimal(30), ge=0, le=80)


class UserUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    password: str | None = Field(default=None, min_length=10, max_length=200)
    role: AssignableRole | None = None
    is_active: bool | None = None
    weekly_target_hours: Decimal | None = Field(default=None, ge=0, le=80)


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    is_active: bool


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    is_active: bool | None = None


class EntryCreate(BaseModel):
    project_id: int
    work_date: date
    hours: Decimal = Hours
    description: str = Field(default="", max_length=2000)
    repo: str | None = Field(default=None, max_length=200)
    commit: str | None = Field(default=None, max_length=300)  # hash or commit URL
    # Only honored for superadmin (logging hours on someone's behalf).
    user_id: int | None = None


class EntryBatchCreate(BaseModel):
    """Total hours over a date range, split across the chosen weekdays."""

    project_id: int
    start: date
    end: date
    total_hours: Decimal = Field(gt=0, le=744, max_digits=6, decimal_places=2)
    # 0 = Monday … 6 = Sunday
    weekdays: list[int] = Field(default=[0, 1, 2, 3, 4, 5], min_length=1, max_length=7)
    description: str = Field(default="", max_length=2000)
    user_id: int | None = None
    repo: str | None = Field(default=None, max_length=200)
    commit: str | None = Field(default=None, max_length=300)  # hash or commit URL


class BulkRejectIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)
    reason: str = Field(min_length=1, max_length=500)


class EntryUpdate(BaseModel):
    project_id: int | None = None
    work_date: date | None = None
    hours: Decimal | None = Field(default=None, gt=0, le=24, max_digits=4, decimal_places=2)
    description: str | None = Field(default=None, max_length=2000)
    repo: str | None = Field(default=None, max_length=200)
    commit: str | None = Field(default=None, max_length=300)  # hash or commit URL


class EntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: int
    user_name: str
    project_id: int
    project_name: str
    work_date: date
    hours: Decimal
    description: str
    repo: str | None
    commit_sha: str | None
    batch_id: uuid.UUID | None
    status: Status
    rejection_reason: str | None
    reviewed_at: datetime | None
    created_at: datetime

    @classmethod
    def of(cls, e) -> "EntryOut":
        return cls(
            id=e.id,
            user_id=e.user_id,
            user_name=e.user.name,
            project_id=e.project_id,
            project_name=e.project.name,
            work_date=e.work_date,
            hours=e.hours,
            description=e.description,
            repo=e.repo,
            commit_sha=e.commit_sha,
            batch_id=e.batch_id,
            status=e.status,
            rejection_reason=e.rejection_reason,
            reviewed_at=e.reviewed_at,
            created_at=e.created_at,
        )


class RejectIn(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class BulkApproveIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)


class PinSetIn(BaseModel):
    password: str = Field(min_length=1, max_length=200)
    pin: str = Field(pattern=r"^\d{6,8}$")


class PinIn(BaseModel):
    pin: str = Field(pattern=r"^\d{6,8}$")


class RatesUpdate(BaseModel):
    bill_rate_usd: Decimal | None = Field(default=None, ge=0, le=1000)
    monthly_pay_mxn: Decimal | None = Field(default=None, ge=0, le=1_000_000)
    pay_start_date: date | None = None


class SettingsUpdate(BaseModel):
    tax_rate: Decimal = Field(ge=0, le=1, decimal_places=4)


InvoiceStatus = Literal["draft", "sent", "paid"]


class InvoiceCreate(BaseModel):
    reference: str = Field(min_length=1, max_length=80)
    notes: str = Field(default="", max_length=2000)
    # Either pick entries, or say how many hours to take from each person (user_id -> hours).
    entry_ids: list[int] = Field(default=[], max_length=2000)
    hours: dict[int, Annotated[Decimal, Field(gt=0, le=2000, decimal_places=2)]] = Field(default={}, max_length=50)
    status: Literal["draft", "sent"] = "draft"


class InvoiceImport(BaseModel):
    """An invoice read from a PDF, and how its hours are shared out."""

    reference: str = Field(min_length=1, max_length=80)
    notes: str = Field(default="", max_length=2000)
    start: date
    end: date
    project_id: int
    total_hours: Decimal = Field(gt=0, le=2000, decimal_places=2)
    split: dict[int, Annotated[Decimal, Field(gt=0, le=744, decimal_places=2)]] = Field(min_length=1, max_length=50)
    rate_usd: Decimal | None = Field(default=None, ge=0, le=1000, decimal_places=2)
    status: Literal["draft", "sent"] = "draft"
    # True = return the plan without saving anything.
    dry_run: bool = False


class InvoiceUpdate(BaseModel):
    reference: str | None = Field(default=None, min_length=1, max_length=80)
    notes: str | None = Field(default=None, max_length=2000)
    status: InvoiceStatus | None = None
