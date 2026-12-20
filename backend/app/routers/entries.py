import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .. import github
from ..db import get_db
from ..deps import require_roles, superadmin_only
from ..models import Project, TimeEntry, User
from ..schemas import (
    BulkApproveIn,
    BulkRejectIn,
    EntryBatchCreate,
    EntryCreate,
    EntryOut,
    EntryUpdate,
    RejectIn,
)
from ..weeks import resolve_range, today_local

router = APIRouter(prefix="/api/entries", tags=["entries"])

# Viewers (Carlos) only download reports; they never touch raw entries.
can_log = require_roles("superadmin", "member")
MAX_HOURS_PER_DAY = Decimal(24)
MAX_BATCH_DAYS = 31
WEEKDAY_NAMES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def _get_entry_for(db: Session, entry_id: int, user: User) -> TimeEntry:
    entry = db.get(TimeEntry, entry_id)
    # A member asking for someone else's entry gets the same 404 as a missing one.
    if entry is None or (user.role != "superadmin" and entry.user_id != user.id):
        raise HTTPException(404, "Registro no encontrado")
    return entry


def _check_not_invoiced(entries: list[TimeEntry]) -> None:
    if any(e.invoice_id is not None for e in entries):
        raise HTTPException(409, "Estas horas ya están en un invoice. Borra el invoice para poder modificarlas")


def _check_project(db: Session, project_id: int) -> None:
    project = db.get(Project, project_id)
    if project is None or not project.is_active:
        raise HTTPException(422, "Proyecto inválido o inactivo")


def _check_date(d: date) -> None:
    if d > today_local():
        raise HTTPException(422, "No puedes registrar horas en fechas futuras")


def _check_daily_cap(db: Session, user_id: int, d: date, hours: Decimal, exclude_id: int | None = None) -> None:
    q = select(func.coalesce(func.sum(TimeEntry.hours), 0)).where(
        TimeEntry.user_id == user_id,
        TimeEntry.work_date == d,
        TimeEntry.status != "rejected",
    )
    if exclude_id is not None:
        q = q.where(TimeEntry.id != exclude_id)
    if Decimal(db.scalar(q)) + hours > MAX_HOURS_PER_DAY:
        raise HTTPException(422, "Ese día ya suma más de 24 horas")


def _resolve_commit(user: User, repo: str | None, commit: str | None) -> tuple[str | None, str | None]:
    """Verified (repo, full hash). Required for members while GitHub is configured."""
    if not github.enabled():
        return None, None
    repo, commit = (repo or "").strip(), (commit or "").strip()
    if not repo and not commit and user.role == "superadmin":
        return None, None
    if not repo or not commit:
        raise HTTPException(422, "Selecciona el repositorio y pon el commit")
    return repo, github.resolve_commit(repo, commit)


def _resolve_owner(db: Session, user: User, requested_id: int | None) -> int:
    if user.role == "superadmin" and requested_id is not None:
        owner = db.get(User, requested_id)
        if owner is None or owner.role == "viewer" or not owner.is_active:
            raise HTTPException(422, "Usuario inválido")
        return owner.id
    return user.id  # members always log for themselves


def _stamp_if_admin(entry: TimeEntry, user: User) -> None:
    if user.role == "superadmin":
        # Your own hours (or hours you log for someone) don't need approval.
        entry.status = "approved"
        entry.reviewed_by_id = user.id
        entry.reviewed_at = datetime.now(timezone.utc)


def split_hours(total: Decimal, days: int) -> list[Decimal]:
    """Split total into `days` parts in 0.25 h steps (0.01 if total isn't a quarter-hour multiple).

    The first days get the leftover steps, so the parts always add up exactly to total.
    """
    step = Decimal("0.25") if (total * 4) == (total * 4).to_integral_value() else Decimal("0.01")
    units = int(total / step)
    base, rem = divmod(units, days)
    return [(base + (1 if i < rem else 0)) * step for i in range(days)]


@router.get("", response_model=list[EntryOut])
def list_entries(
    start: date | None = None,
    end: date | None = None,
    user_id: int | None = None,
    status: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(can_log),
):
    q = select(TimeEntry).order_by(TimeEntry.work_date.desc(), TimeEntry.id.desc())
    if status == "pending" and start is None and end is None:
        pass  # approval queue: all pending entries, regardless of date
    else:
        s, e = resolve_range(start, end)
        q = q.where(TimeEntry.work_date.between(s, e))
    if status:
        if status not in ("pending", "approved", "rejected"):
            raise HTTPException(422, "status inválido")
        q = q.where(TimeEntry.status == status)
    if user.role != "superadmin":
        q = q.where(TimeEntry.user_id == user.id)
    elif user_id is not None:
        q = q.where(TimeEntry.user_id == user_id)
    return [EntryOut.of(e) for e in db.scalars(q.limit(2000)).unique().all()]


@router.post("", response_model=EntryOut, status_code=201)
def create_entry(body: EntryCreate, db: Session = Depends(get_db), user: User = Depends(can_log)):
    owner_id = _resolve_owner(db, user, body.user_id)
    _check_project(db, body.project_id)
    _check_date(body.work_date)
    _check_daily_cap(db, owner_id, body.work_date, body.hours)
    repo, sha = _resolve_commit(user, body.repo, body.commit)

    entry = TimeEntry(
        user_id=owner_id,
        project_id=body.project_id,
        work_date=body.work_date,
        hours=body.hours,
        description=body.description.strip(),
        repo=repo,
        commit_sha=sha,
        status="pending",
    )
    _stamp_if_admin(entry, user)
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return EntryOut.of(entry)


@router.post("/batch", response_model=list[EntryOut], status_code=201)
def create_batch(body: EntryBatchCreate, db: Session = Depends(get_db), user: User = Depends(can_log)):
    """Log a total of hours for a date range: it's split evenly across the chosen weekdays.

    All or nothing: if any day fails validation, nothing is saved.
    """
    if body.end < body.start:
        raise HTTPException(422, "La fecha final debe ser igual o posterior a la inicial")
    if (body.end - body.start).days + 1 > MAX_BATCH_DAYS:
        raise HTTPException(422, f"El rango máximo es de {MAX_BATCH_DAYS} días")
    if any(d < 0 or d > 6 for d in body.weekdays):
        raise HTTPException(422, "Días de la semana inválidos")
    owner_id = _resolve_owner(db, user, body.user_id)
    _check_project(db, body.project_id)
    _check_date(body.end)

    weekdays = set(body.weekdays)
    days = [body.start + timedelta(days=i) for i in range((body.end - body.start).days + 1)]
    days = [d for d in days if d.weekday() in weekdays]
    if not days:
        raise HTTPException(422, "No hay días seleccionados dentro de ese rango")

    parts = split_hours(body.total_hours, len(days))
    if parts[-1] <= 0:
        raise HTTPException(422, f"{body.total_hours} h no alcanzan para repartirse en {len(days)} días")
    if parts[0] > MAX_HOURS_PER_DAY:
        raise HTTPException(422, f"Serían {parts[0]} h por día; el máximo es 24")
    for d, h in zip(days, parts):
        try:
            _check_daily_cap(db, owner_id, d, h)
        except HTTPException:
            raise HTTPException(422, f"El {WEEKDAY_NAMES[d.weekday()]} {d:%d/%m} ya pasaría de 24 horas")

    repo, sha = _resolve_commit(user, body.repo, body.commit)

    batch_id = uuid.uuid4()
    entries = []
    for d, h in zip(days, parts):
        e = TimeEntry(
            user_id=owner_id, project_id=body.project_id, work_date=d, hours=h,
            description=body.description.strip(), status="pending", batch_id=batch_id,
            repo=repo, commit_sha=sha,
        )
        _stamp_if_admin(e, user)
        entries.append(e)
    db.add_all(entries)
    db.commit()
    for e in entries:
        db.refresh(e)
    return [EntryOut.of(e) for e in entries]


@router.delete("/batch/{batch_id}", status_code=204)
def delete_batch(batch_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(can_log)):
    entries = db.scalars(select(TimeEntry).where(TimeEntry.batch_id == batch_id)).unique().all()
    if not entries or (user.role != "superadmin" and any(e.user_id != user.id for e in entries)):
        raise HTTPException(404, "Registro no encontrado")
    _check_not_invoiced(entries)
    if user.role != "superadmin" and any(e.status == "approved" for e in entries):
        raise HTTPException(409, "Este rango ya tiene días aprobados; borra solo los días pendientes")
    for e in entries:
        db.delete(e)
    db.commit()
    return Response(status_code=204)


@router.patch("/{entry_id}", response_model=EntryOut)
def update_entry(
    entry_id: int,
    body: EntryUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(can_log),
):
    entry = _get_entry_for(db, entry_id, user)
    _check_not_invoiced([entry])
    if user.role != "superadmin" and entry.status == "approved":
        raise HTTPException(409, "Las horas aprobadas ya no se pueden editar")

    data = body.model_dump(exclude_unset=True)
    if "project_id" in data and data["project_id"] != entry.project_id:
        _check_project(db, data["project_id"])
    if "work_date" in data:
        _check_date(data["work_date"])
    new_date = data.get("work_date", entry.work_date)
    new_hours = data.get("hours", entry.hours)
    _check_daily_cap(db, entry.user_id, new_date, new_hours, exclude_id=entry.id)

    if "description" in data and data["description"] is not None:
        data["description"] = data["description"].strip()
    new_repo = data.pop("repo", None)
    new_commit = data.pop("commit", None)
    repo = entry.repo if new_repo is None else new_repo.strip()
    commit = entry.commit_sha if new_commit is None else new_commit.strip()
    # Only ask GitHub when something changed (or a member still owes the commit).
    changed = (repo, commit) != (entry.repo, entry.commit_sha)
    if github.enabled() and (changed or (user.role != "superadmin" and not entry.commit_sha)):
        entry.repo, entry.commit_sha = _resolve_commit(user, repo, commit)

    for field, value in data.items():
        if value is not None:
            setattr(entry, field, value)

    if user.role != "superadmin":
        # Any change by the member sends it back to the approval queue.
        entry.status = "pending"
        entry.reviewed_by_id = None
        entry.reviewed_at = None
        entry.rejection_reason = None
    db.commit()
    db.refresh(entry)
    return EntryOut.of(entry)


@router.delete("/{entry_id}", status_code=204)
def delete_entry(entry_id: int, db: Session = Depends(get_db), user: User = Depends(can_log)):
    entry = _get_entry_for(db, entry_id, user)
    _check_not_invoiced([entry])
    if user.role != "superadmin" and entry.status == "approved":
        raise HTTPException(409, "Las horas aprobadas ya no se pueden borrar")
    db.delete(entry)
    db.commit()
    return Response(status_code=204)


def _review(db: Session, ids: list[int], admin: User, new_status: str, reason: str | None = None) -> int:
    # Conditional update: only pending rows change, so double clicks / retries are harmless.
    result = db.execute(
        update(TimeEntry)
        .where(TimeEntry.id.in_(ids), TimeEntry.status == "pending")
        .values(
            status=new_status,
            reviewed_by_id=admin.id,
            reviewed_at=datetime.now(timezone.utc),
            rejection_reason=reason,
        )
    )
    db.commit()
    return result.rowcount


@router.post("/{entry_id}/approve", response_model=EntryOut)
def approve_entry(entry_id: int, db: Session = Depends(get_db), admin: User = Depends(superadmin_only)):
    entry = _get_entry_for(db, entry_id, admin)
    if entry.status != "approved":
        if _review(db, [entry_id], admin, "approved") == 0:
            raise HTTPException(409, "Solo se pueden aprobar registros pendientes")
    db.refresh(entry)
    return EntryOut.of(entry)


@router.post("/{entry_id}/reject", response_model=EntryOut)
def reject_entry(
    entry_id: int,
    body: RejectIn,
    db: Session = Depends(get_db),
    admin: User = Depends(superadmin_only),
):
    entry = _get_entry_for(db, entry_id, admin)
    if _review(db, [entry_id], admin, "rejected", body.reason.strip()) == 0:
        raise HTTPException(409, "Solo se pueden rechazar registros pendientes")
    db.refresh(entry)
    return EntryOut.of(entry)


@router.post("/approve-bulk")
def approve_bulk(body: BulkApproveIn, db: Session = Depends(get_db), admin: User = Depends(superadmin_only)):
    return {"approved": _review(db, body.ids, admin, "approved")}


@router.post("/reject-bulk")
def reject_bulk(body: BulkRejectIn, db: Session = Depends(get_db), admin: User = Depends(superadmin_only)):
    return {"rejected": _review(db, body.ids, admin, "rejected", body.reason.strip())}
