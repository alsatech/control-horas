from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from .config import get_settings

MAX_RANGE_DAYS = 366


def today_local() -> date:
    return datetime.now(ZoneInfo(get_settings().APP_TZ)).date()


def week_bounds(d: date) -> tuple[date, date]:
    """Monday..Sunday containing d."""
    start = d - timedelta(days=d.weekday())
    return start, start + timedelta(days=6)


def resolve_range(start: date | None, end: date | None) -> tuple[date, date]:
    if start is None and end is None:
        return week_bounds(today_local())
    if start is None or end is None:
        raise HTTPException(422, "Envía start y end juntos")
    if end < start:
        raise HTTPException(422, "end debe ser igual o posterior a start")
    if (end - start).days > MAX_RANGE_DAYS:
        raise HTTPException(422, f"El rango máximo es de {MAX_RANGE_DAYS} días")
    return start, end
