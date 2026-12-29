"""Money: what TFA pays, what you pay your team, and what you keep.

Only the superadmin can reach these endpoints, and (except for status/pin/unlock)
only with a PIN unlock token that expires after 10 minutes.
"""

import calendar
import logging
from typing import Literal
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import payments_unlocked, superadmin_only
from ..models import DEFAULT_TAX_RATE, Invoice, PaymentSettings, TimeEntry, User
from ..schemas import PinIn, PinSetIn, RatesUpdate, SettingsUpdate
from ..security import (
    PAYMENTS_UNLOCK_MINUTES,
    create_payments_token,
    hash_password,
    verify_password,
)
from ..weeks import resolve_range, today_local

router = APIRouter(prefix="/api/payments", tags=["payments"])
log = logging.getLogger("payments")

MAX_PIN_ATTEMPTS = 5
LOCKOUT = timedelta(minutes=15)
WEEKS_PER_MONTH = Decimal(52) / Decimal(12)  # ≈ 4.33
TWO = Decimal("0.01")


def q2(x) -> Decimal:
    return Decimal(x).quantize(TWO, rounding=ROUND_HALF_UP)


def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


# ---------- PIN ----------

@router.get("/status")
def pin_status(admin: User = Depends(superadmin_only)):
    locked = admin.pin_locked_until if admin.pin_locked_until and admin.pin_locked_until > datetime.now(timezone.utc) else None
    return {"pin_set": admin.payments_pin_hash is not None, "locked_until": locked}


@router.post("/pin", status_code=204)
def set_pin(body: PinSetIn, db: Session = Depends(get_db), admin: User = Depends(superadmin_only)):
    """Create or change the PIN. Requires your account password."""
    user = db.get(User, admin.id, with_for_update=True)
    if not verify_password(body.password, user.password_hash):
        log.warning("payments_pin_change_denied user_id=%s", user.id)
        raise HTTPException(403, "Contraseña incorrecta")
    user.payments_pin_hash = hash_password(body.pin)
    user.pin_failed_attempts = 0
    user.pin_locked_until = None
    db.commit()
    log.info("payments_pin_set user_id=%s", user.id)
    return Response(status_code=204)


@router.post("/unlock")
def unlock(body: PinIn, response: Response, db: Session = Depends(get_db), admin: User = Depends(superadmin_only)):
    no_store(response)
    user = db.get(User, admin.id, with_for_update=True)
    now = datetime.now(timezone.utc)
    if user.payments_pin_hash is None:
        raise HTTPException(409, "Primero crea tu PIN")
    if user.pin_locked_until and user.pin_locked_until > now:
        raise HTTPException(423, "Demasiados intentos. Intenta de nuevo más tarde")

    if not verify_password(body.pin, user.payments_pin_hash):
        user.pin_failed_attempts += 1
        left = MAX_PIN_ATTEMPTS - user.pin_failed_attempts
        if left <= 0:
            user.pin_failed_attempts = 0
            user.pin_locked_until = now + LOCKOUT
            db.commit()
            log.warning("payments_pin_locked user_id=%s", user.id)
            raise HTTPException(423, "PIN bloqueado por 15 minutos")
        db.commit()
        log.warning("payments_pin_failed user_id=%s attempts_left=%s", user.id, left)
        raise HTTPException(403, f"PIN incorrecto. Te quedan {left} intentos")

    user.pin_failed_attempts = 0
    user.pin_locked_until = None
    db.commit()
    log.info("payments_unlocked user_id=%s", user.id)
    return {"payments_token": create_payments_token(user.id), "expires_in": PAYMENTS_UNLOCK_MINUTES * 60}


# ---------- Rates ----------

@router.get("/rates")
def list_rates(response: Response, db: Session = Depends(get_db), _: User = Depends(payments_unlocked)):
    no_store(response)
    people = db.scalars(select(User).where(User.role != "viewer").order_by(User.name)).all()
    return [
        {
            "user_id": p.id, "name": p.name, "role": p.role, "is_active": p.is_active,
            "weekly_target_hours": p.weekly_target_hours,
            "bill_rate_usd": p.bill_rate_usd, "monthly_pay_mxn": p.monthly_pay_mxn,
            "pay_start_date": p.pay_start_date,
        }
        for p in people
    ]


@router.patch("/rates/{user_id}")
def update_rates(
    user_id: int, body: RatesUpdate, response: Response,
    db: Session = Depends(get_db), admin: User = Depends(payments_unlocked),
):
    no_store(response)
    user = db.get(User, user_id)
    if user is None or user.role == "viewer":
        raise HTTPException(404, "Usuario no encontrado")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(user, field, value)
    db.commit()
    log.info("payments_rates_updated by=%s user_id=%s", admin.id, user_id)
    return {"user_id": user.id, "bill_rate_usd": user.bill_rate_usd, "monthly_pay_mxn": user.monthly_pay_mxn,
            "pay_start_date": user.pay_start_date}


# ---------- Settings ----------

def current_tax_rate(db: Session) -> Decimal:
    row = db.get(PaymentSettings, 1)
    return row.tax_rate if row else DEFAULT_TAX_RATE


@router.get("/settings")
def read_settings(response: Response, db: Session = Depends(get_db), _: User = Depends(payments_unlocked)):
    no_store(response)
    return {"tax_rate": current_tax_rate(db)}


@router.patch("/settings")
def update_settings(
    body: SettingsUpdate, response: Response,
    db: Session = Depends(get_db), admin: User = Depends(payments_unlocked),
):
    no_store(response)
    row = db.get(PaymentSettings, 1)
    if row is None:
        row = PaymentSettings(id=1)
        db.add(row)
    row.tax_rate = body.tax_rate
    db.commit()
    log.info("payments_settings_updated by=%s", admin.id)
    return {"tax_rate": row.tax_rate}


# ---------- Report ----------

def prorated_monthly(amount: Decimal, start: date, end: date) -> Decimal:
    """A fixed monthly amount spread over [start, end] by calendar month.

    A full calendar month gives exactly `amount`; a partial month gives
    amount × days_covered / days_in_that_month.
    """
    total = Decimal(0)
    d = start
    while d <= end:
        days_in_month = calendar.monthrange(d.year, d.month)[1]
        month_end = date(d.year, d.month, days_in_month)
        seg_end = min(end, month_end)
        total += amount * Decimal((seg_end - d).days + 1) / Decimal(days_in_month)
        d = seg_end + timedelta(days=1)
    return total


@router.get("/report")
def report(
    response: Response,
    start: date | None = None,
    end: date | None = None,
    fx: Decimal = Query(default=Decimal("17.50"), gt=0, le=100, description="MXN por 1 USD"),
    invoice_id: int | None = Query(default=None, description="Solo este invoice; ignora start/end"),
    status: Literal["sent", "paid"] | None = Query(default=None, description="Solo invoices en este estado (por fecha)"),
    db: Session = Depends(get_db),
    admin: User = Depends(payments_unlocked),
):
    no_store(response)
    where = [TimeEntry.status == "approved"]
    if invoice_id is not None:
        # One invoice, whatever its dates or status: the period is the span of its work days.
        inv = db.get(Invoice, invoice_id)
        if inv is None:
            raise HTTPException(404, "Invoice no encontrado")
        span = db.execute(
            select(func.min(TimeEntry.work_date), func.max(TimeEntry.work_date)).where(TimeEntry.invoice_id == inv.id)
        ).one()
        if span[0] is None:
            raise HTTPException(422, "Ese invoice no tiene horas")
        s, e = span
        where.append(TimeEntry.invoice_id == inv.id)
    else:
        s, e = resolve_range(start, end)
        # Only hours on an invoice that already left: "sent" (waiting) or "paid". Drafts don't count.
        where += [TimeEntry.work_date.between(s, e), Invoice.status.in_((status,) if status else ("sent", "paid"))]
    invoiced = db.execute(
        select(TimeEntry.user_id, Invoice.reference, Invoice.status, Invoice.rate_usd, func.sum(TimeEntry.hours))
        .join(Invoice, TimeEntry.invoice_id == Invoice.id)
        .where(*where)
        .group_by(TimeEntry.user_id, Invoice.id, Invoice.reference, Invoice.status)
        .order_by(Invoice.id)
    ).all()
    invoices_by_user: dict[int, list[dict]] = {}
    for user_id, reference, status, rate, h in invoiced:
        invoices_by_user.setdefault(user_id, []).append(
            {"reference": reference, "status": status, "hours": q2(h), "rate_usd": rate}
        )

    people = db.scalars(select(User).where(User.role != "viewer").order_by(User.name)).all()
    lines, missing = [], []
    tot = {"paid_usd": Decimal(0), "incoming_usd": Decimal(0), "payout_mxn": Decimal(0), "team_profit_mxn": Decimal(0)}

    for p in people:
        invoices = invoices_by_user.get(p.id, [])
        h = sum((i["hours"] for i in invoices), Decimal(0))
        paid_monthly = p.monthly_pay_mxn is not None and p.is_active
        if h == 0 and not paid_monthly:
            continue
        # An imported invoice carries its own rate; otherwise the person's rate applies.
        rates = [i["rate_usd"] if i["rate_usd"] is not None else p.bill_rate_usd for i in invoices]
        if None in rates or (not invoices and p.bill_rate_usd is None):
            missing.append(p.name)
        amounts = [i["hours"] * (r or 0) for i, r in zip(invoices, rates)]
        billed_usd = sum(amounts, Decimal(0))
        paid_usd = sum((a for i, a in zip(invoices, amounts) if i["status"] == "paid"), Decimal(0))
        billed_mxn = billed_usd * fx

        payout = Decimal(0)
        if paid_monthly:
            # No pay for days before the agreed start date.
            pay_start = max(s, p.pay_start_date) if p.pay_start_date else s
            payout = prorated_monthly(p.monthly_pay_mxn, pay_start, e) if pay_start <= e else Decimal(0)

        line = {
            "user_id": p.id, "name": p.name, "is_self": p.id == admin.id,
            "invoices": invoices, "hours": q2(h), "bill_rate_usd": p.bill_rate_usd,
            "effective_rate_usd": q2(billed_usd / h) if h else p.bill_rate_usd,
            "billed_usd": q2(billed_usd), "billed_mxn": q2(billed_mxn),
            "monthly_pay_mxn": p.monthly_pay_mxn,
            "payout_mxn": q2(payout), "profit_mxn": q2(billed_mxn - payout),
            "projection": None,
        }
        if paid_monthly:
            exp_hours = p.weekly_target_hours * WEEKS_PER_MONTH
            exp_billed_mxn = exp_hours * (p.bill_rate_usd or 0) * fx
            line["projection"] = {
                "hours_per_month": q2(exp_hours),
                "billed_usd": q2(exp_hours * (p.bill_rate_usd or 0)),
                "billed_mxn": q2(exp_billed_mxn),
                "profit_mxn": q2(exp_billed_mxn - p.monthly_pay_mxn),
            }
            tot["team_profit_mxn"] += billed_mxn - payout
        tot["incoming_usd"] += billed_usd
        tot["paid_usd"] += paid_usd
        tot["payout_mxn"] += payout
        lines.append(line)

    incoming_mxn = tot["incoming_usd"] * fx
    tax_rate = current_tax_rate(db)
    taxes_mxn = incoming_mxn * tax_rate
    net_profit_mxn = incoming_mxn - taxes_mxn - tot["payout_mxn"]
    log.info("payments_report_viewed user_id=%s start=%s end=%s", admin.id, s, e)
    return {
        "start": s, "end": e, "invoice_id": invoice_id, "fx": fx, "in_progress": e > today_local(), "lines": lines, "missing_bill_rates": missing,
        "tax_rate": tax_rate,
        "totals": {
            "incoming_usd": q2(tot["incoming_usd"]),
            "incoming_mxn": q2(incoming_mxn),
            "paid_mxn": q2(tot["paid_usd"] * fx),
            "pending_mxn": q2(incoming_mxn - tot["paid_usd"] * fx),
            "payout_mxn": q2(tot["payout_mxn"]),
            "team_profit_mxn": q2(tot["team_profit_mxn"]),
            "taxes_mxn": q2(taxes_mxn),
            "net_profit_mxn": q2(net_profit_mxn),
            "you_keep_mxn": q2(incoming_mxn - tot["payout_mxn"]),
            "you_keep_usd": q2(tot["incoming_usd"] - tot["payout_mxn"] / fx),
        },
    }
