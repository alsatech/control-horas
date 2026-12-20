"""Invoices to Remote: which approved hours were already billed, and in what state.

Superadmin only. An entry belongs to at most one invoice, so hours can't be billed twice.
Invoiced entries are frozen (can't be edited or deleted) until the invoice is deleted.
"""

import logging
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import superadmin_only
from ..models import Invoice, TimeEntry, User
from ..schemas import EntryOut, InvoiceCreate, InvoiceUpdate

router = APIRouter(prefix="/api/invoices", tags=["invoices"])
log = logging.getLogger("invoices")

DUPLICATE_REF = "Ya existe un invoice con ese número"


def _entries(db: Session, invoice_id: int) -> list[TimeEntry]:
    q = select(TimeEntry).where(TimeEntry.invoice_id == invoice_id).order_by(TimeEntry.work_date, TimeEntry.id)
    return list(db.scalars(q).unique().all())


def _out(inv: Invoice, entries: list[TimeEntry], with_entries: bool = False) -> dict:
    by_person: dict[str, Decimal] = {}
    for e in entries:
        by_person[e.user.name] = by_person.get(e.user.name, Decimal(0)) + e.hours
    out = {
        "id": inv.id, "reference": inv.reference, "status": inv.status, "notes": inv.notes,
        "sent_at": inv.sent_at, "paid_at": inv.paid_at, "created_at": inv.created_at,
        "entry_count": len(entries),
        "hours": sum((e.hours for e in entries), Decimal(0)),
        "start": min((e.work_date for e in entries), default=None),
        "end": max((e.work_date for e in entries), default=None),
        "projects": sorted({e.project.name for e in entries}),
        "by_person": [{"name": n, "hours": h} for n, h in sorted(by_person.items())],
    }
    if with_entries:
        out["entries"] = [EntryOut.of(e) for e in entries]
    return out


def _get(db: Session, invoice_id: int) -> Invoice:
    inv = db.get(Invoice, invoice_id)
    if inv is None:
        raise HTTPException(404, "Invoice no encontrado")
    return inv


def _take_oldest(db: Session, user_id: int, wanted: Decimal) -> set[int]:
    """Ids adding up to exactly `wanted` hours, oldest first. The last entry is split if needed."""
    q = (
        select(TimeEntry)
        .where(TimeEntry.user_id == user_id, TimeEntry.status == "approved", TimeEntry.invoice_id.is_(None))
        .order_by(TimeEntry.work_date, TimeEntry.id)
        .with_for_update(of=TimeEntry)
    )
    entries = db.scalars(q).unique().all()
    available = sum((e.hours for e in entries), Decimal(0))
    if wanted > available:
        name = db.get(User, user_id)
        raise HTTPException(422, f"{name.name if name else 'Esa persona'} solo tiene {available} h por facturar")

    ids, left = set(), wanted
    for e in entries:
        if left <= 0:
            break
        if e.hours > left:
            # The rest of this day stays available for the next invoice.
            rest = {c.key: getattr(e, c.key) for c in TimeEntry.__table__.columns
                    if c.key not in ("id", "created_at", "updated_at")}
            db.add(TimeEntry(**{**rest, "hours": e.hours - left}))
            e.hours = left
        ids.add(e.id)
        left -= e.hours
    db.flush()
    return ids


def _apply_status(inv: Invoice, new: str) -> None:
    now = datetime.now(timezone.utc)
    if new == "draft":
        inv.sent_at = inv.paid_at = None
    elif new == "sent":
        inv.sent_at = inv.sent_at or now
        inv.paid_at = None
    else:
        inv.sent_at = inv.sent_at or now
        inv.paid_at = inv.paid_at or now
    inv.status = new


@router.get("/pending", response_model=list[EntryOut])
def pending(db: Session = Depends(get_db), _: User = Depends(superadmin_only)):
    """Approved hours that are not on any invoice yet."""
    q = (
        select(TimeEntry)
        .where(TimeEntry.status == "approved", TimeEntry.invoice_id.is_(None))
        .order_by(TimeEntry.work_date.desc(), TimeEntry.id.desc())
        .limit(2000)
    )
    return [EntryOut.of(e) for e in db.scalars(q).unique().all()]


@router.get("")
def list_invoices(db: Session = Depends(get_db), _: User = Depends(superadmin_only)):
    invoices = db.scalars(select(Invoice).order_by(Invoice.created_at.desc(), Invoice.id.desc())).all()
    by_inv: dict[int, list[TimeEntry]] = {i.id: [] for i in invoices}
    if invoices:
        q = select(TimeEntry).where(TimeEntry.invoice_id.in_(by_inv)).order_by(TimeEntry.work_date)
        for e in db.scalars(q).unique().all():
            by_inv[e.invoice_id].append(e)
    return [_out(i, by_inv[i.id]) for i in invoices]


@router.get("/{invoice_id}")
def get_invoice(invoice_id: int, db: Session = Depends(get_db), _: User = Depends(superadmin_only)):
    inv = _get(db, invoice_id)
    return _out(inv, _entries(db, inv.id), with_entries=True)


@router.post("", status_code=201)
def create_invoice(body: InvoiceCreate, db: Session = Depends(get_db), admin: User = Depends(superadmin_only)):
    if bool(body.entry_ids) == bool(body.hours):
        raise HTTPException(422, "Selecciona registros o escribe cuántas horas facturar de cada persona")
    ids = set(body.entry_ids)
    inv = Invoice(reference=body.reference.strip(), notes=body.notes.strip(), created_by_id=admin.id)
    if not inv.reference:
        raise HTTPException(422, "El número del invoice no puede estar vacío")
    _apply_status(inv, body.status)
    db.add(inv)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, DUPLICATE_REF)

    for user_id, wanted in sorted(body.hours.items()):
        ids |= _take_oldest(db, user_id, wanted)

    # Conditional claim: only approved, not-yet-invoiced entries. If anything is
    # missing (already invoiced, still pending, nonexistent) nothing is saved.
    result = db.execute(
        update(TimeEntry)
        .where(TimeEntry.id.in_(ids), TimeEntry.status == "approved", TimeEntry.invoice_id.is_(None))
        .values(invoice_id=inv.id)
    )
    if result.rowcount != len(ids):
        db.rollback()
        raise HTTPException(409, "Algunas horas ya están en otro invoice o no están aprobadas. Recarga la lista")
    db.commit()
    log.info("invoice_created id=%s by=%s entries=%s status=%s", inv.id, admin.id, len(ids), inv.status)
    return _out(inv, _entries(db, inv.id), with_entries=True)


@router.patch("/{invoice_id}")
def update_invoice(
    invoice_id: int, body: InvoiceUpdate, db: Session = Depends(get_db), admin: User = Depends(superadmin_only)
):
    inv = db.get(Invoice, invoice_id, with_for_update=True)
    if inv is None:
        raise HTTPException(404, "Invoice no encontrado")
    data = body.model_dump(exclude_unset=True)
    if data.get("reference") is not None:
        inv.reference = data["reference"].strip()
        if not inv.reference:
            raise HTTPException(422, "El número del invoice no puede estar vacío")
    if data.get("notes") is not None:
        inv.notes = data["notes"].strip()
    if data.get("status") is not None and data["status"] != inv.status:
        _apply_status(inv, data["status"])
        log.info("invoice_status id=%s by=%s status=%s", inv.id, admin.id, inv.status)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, DUPLICATE_REF)
    return _out(inv, _entries(db, inv.id), with_entries=True)


@router.delete("/{invoice_id}", status_code=204)
def delete_invoice(invoice_id: int, db: Session = Depends(get_db), admin: User = Depends(superadmin_only)):
    """Deleting releases its hours so they can go on another invoice. Paid invoices are kept."""
    inv = db.get(Invoice, invoice_id, with_for_update=True)
    if inv is None:
        raise HTTPException(404, "Invoice no encontrado")
    if inv.status == "paid":
        raise HTTPException(409, "Un invoice pagado no se puede borrar. Regrésalo a enviado primero")
    db.execute(update(TimeEntry).where(TimeEntry.invoice_id == inv.id).values(invoice_id=None))
    db.delete(inv)
    db.commit()
    log.info("invoice_deleted id=%s by=%s", invoice_id, admin.id)
    return Response(status_code=204)
