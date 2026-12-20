import csv
import io
from collections import defaultdict
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import require_roles
from ..models import TimeEntry, User
from ..pdf import build_hours_pdf
from ..weeks import resolve_range, today_local, week_bounds

router = APIRouter(prefix="/api/reports", tags=["reports"])

# Solo superadmin y viewer (Carlos). Los colaboradores (member) solo registran sus horas.
can_view_reports = require_roles("superadmin", "viewer")


def _approved_entries(db: Session, start: date, end: date, user_id: int | None = None) -> list[TimeEntry]:
    """Reports only ever contain approved hours, optionally for a single person."""
    q = (
        select(TimeEntry)
        .where(TimeEntry.status == "approved", TimeEntry.work_date.between(start, end))
        .order_by(TimeEntry.work_date, TimeEntry.id)
    )
    if user_id is not None:
        q = q.where(TimeEntry.user_id == user_id)
    return list(db.scalars(q).unique().all())


def _summarize(entries: list[TimeEntry], start: date, end: date) -> dict:
    by_user: dict[int, dict] = {}
    by_project: dict[int, dict] = {}
    total = Decimal(0)
    for e in entries:
        u = by_user.setdefault(e.user_id, {"user_id": e.user_id, "name": e.user.name, "total_hours": Decimal(0), "_p": defaultdict(Decimal)})
        u["total_hours"] += e.hours
        u["_p"][(e.project_id, e.project.name)] += e.hours
        p = by_project.setdefault(e.project_id, {"project_id": e.project_id, "name": e.project.name, "hours": Decimal(0)})
        p["hours"] += e.hours
        total += e.hours
    users = []
    for u in sorted(by_user.values(), key=lambda x: x["name"]):
        u["projects"] = [{"project_id": pid, "name": n, "hours": h} for (pid, n), h in sorted(u.pop("_p").items(), key=lambda kv: kv[0][1])]
        users.append(u)
    return {
        "start": start,
        "end": end,
        "total_hours": total,
        "users": users,
        "projects": sorted(by_project.values(), key=lambda x: x["name"]),
        "entries": [
            {
                "id": e.id,
                "work_date": e.work_date,
                "user_name": e.user.name,
                "project_name": e.project.name,
                "hours": e.hours,
                "description": e.description,
                "repo": e.repo,
                "commit_sha": e.commit_sha,
            }
            for e in entries
        ],
    }


@router.get("/hours")
def hours_report(
    start: date | None = None,
    end: date | None = None,
    user_id: int | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(can_view_reports),
):
    s, e = resolve_range(start, end)
    return _summarize(_approved_entries(db, s, e, user_id), s, e)


@router.get("/hours.csv")
def hours_csv(
    start: date | None = None,
    end: date | None = None,
    user_id: int | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(can_view_reports),
):
    s, e = resolve_range(start, end)
    buf = io.StringIO()
    buf.write("﻿")  # BOM so Excel opens accents correctly
    w = csv.writer(buf)
    w.writerow(["Fecha", "Persona", "Proyecto", "Horas", "Descripción", "Repo", "Commit"])
    for entry in _approved_entries(db, s, e, user_id):
        w.writerow([entry.work_date.isoformat(), entry.user.name, entry.project.name, f"{entry.hours:.2f}", entry.description,
                    entry.repo or "", entry.commit_sha or ""])
    return Response(
        buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="horas_{s}_{e}.csv"'},
    )


@router.get("/hours.pdf")
def hours_pdf(
    start: date | None = None,
    end: date | None = None,
    user_id: int | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(can_view_reports),
):
    s, e = resolve_range(start, end)
    pdf = build_hours_pdf(_summarize(_approved_entries(db, s, e, user_id), s, e))
    return Response(
        pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="horas_{s}_{e}.pdf"'},
    )


@router.get("/people")
def report_people(db: Session = Depends(get_db), _: User = Depends(can_view_reports)):
    """Personas que se pueden filtrar en los reportes (activas, sin viewers)."""
    people = db.scalars(select(User).where(User.is_active.is_(True), User.role != "viewer").order_by(User.name)).all()
    return [{"id": p.id, "name": p.name} for p in people]


@router.get("/progress")
def weekly_progress(
    week_of: date | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(can_view_reports),
):
    """Hours this week vs each person's weekly target (approved and pending)."""
    s, e = week_bounds(week_of or today_local())
    people_q = select(User).where(User.is_active.is_(True), User.role != "viewer").order_by(User.name)
    people = db.scalars(people_q).all()

    rows = db.execute(
        select(TimeEntry.user_id, TimeEntry.status, func.sum(TimeEntry.hours))
        .where(TimeEntry.work_date.between(s, e), TimeEntry.status != "rejected")
        .group_by(TimeEntry.user_id, TimeEntry.status)
    ).all()
    sums: dict[tuple[int, str], Decimal] = {(uid, st): h for uid, st, h in rows}

    out = []
    for p in people:
        approved = sums.get((p.id, "approved"), Decimal(0))
        pending = sums.get((p.id, "pending"), Decimal(0))
        # Viewers (Carlos) see approved hours only.
        if user.role == "viewer":
            pending = Decimal(0)
        out.append(
            {
                "user_id": p.id,
                "name": p.name,
                "target_hours": p.weekly_target_hours,
                "approved_hours": approved,
                "pending_hours": pending,
                "remaining_hours": max(Decimal(0), p.weekly_target_hours - approved - pending),
            }
        )
    return {"start": s, "end": e, "people": out}
