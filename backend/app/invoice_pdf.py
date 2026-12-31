"""Reads the fields we need from a Remote invoice PDF. The file is never stored."""

import io
import re
from datetime import date, datetime
from decimal import Decimal

from pypdf import PdfReader

MAX_PAGES = 5
DATE = r"([A-Z][a-z]+ \d{1,2}, \d{4})"


class InvoiceParseError(ValueError):
    pass


def extract_text(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
        return "\n".join(p.extract_text() or "" for p in reader.pages[:MAX_PAGES])
    except Exception as exc:  # pypdf raises many types on damaged files
        raise InvoiceParseError("No se pudo leer el PDF") from exc


def _date(text: str) -> date:
    return datetime.strptime(text, "%B %d, %Y").date()


def _number(text: str) -> Decimal:
    return Decimal(text.replace(",", ""))


def _heading(words: str) -> str:
    """Remote's headings are letter-spaced, so pypdf returns "S E R V I C E"."""
    return r"\s*".join(words.replace(" ", ""))


def parse_text(text: str) -> dict:
    flat = " ".join(text.split())
    reference = re.search(r"\bInvoice\s+([A-Za-z0-9][\w./-]*\d[\w./-]*)", flat)
    period = re.search(rf"{_heading('SERVICE PERIOD')}.*?{DATE}\s*[-–—]\s*{DATE}", flat, re.I)
    # The rate is optional: some invoices only say "45 hours".
    lines = re.findall(r"(\d[\d,]*(?:\.\d+)?)\s*hours?\b(?:\s*[×x*]\s*USD\s*(\d[\d,]*(?:\.\d+)?))?", flat, re.I)
    missing = [n for n, v in (("el número", reference), ("el periodo", period), ("las horas", lines)) if not v]
    if missing:
        raise InvoiceParseError(f"El PDF no parece un invoice de Remote: no encontré {', '.join(missing)}")

    rates = {_number(r) for _, r in lines if r}
    if len(rates) > 1:
        raise InvoiceParseError("El invoice tiene varias tarifas; captúralo a mano")
    try:
        start, end = _date(period[1]), _date(period[2])
        hours = sum((_number(h) for h, _ in lines), Decimal(0))
        rate = rates.pop() if rates else None
    except (ValueError, ArithmeticError) as exc:
        raise InvoiceParseError("No entendí las fechas o cantidades del PDF") from exc

    warnings = []
    total = re.search(r"\bTotal\s*\$\s*([\d.,]+)", flat)
    if rate is None and total and hours:
        rate = (_number(total[1]) / hours).quantize(Decimal("0.01"))
    if rate is None:
        warnings.append("El PDF no dice tarifa ni total: en Pagos se usa la tarifa de cada persona")
    elif total and _number(total[1]) != hours * rate:
        warnings.append(f"El total del PDF (USD {total[1]}) no coincide con horas × tarifa")
    # Remote repeats the dates inside the item text; tell the user if they disagree.
    item = re.search(r"\(([A-Z][a-z]{2}) (\d{1,2})\s*[–—-]\s*(\d{1,2}), (\d{4})\)", flat)
    if item and (int(item[2]), int(item[3])) != (start.day, end.day):
        warnings.append(
            f"El concepto dice {item[1]} {item[2]}–{item[3]} pero el periodo de servicio es "
            f"{start:%d/%m} a {end:%d/%m}. Se usa el periodo de servicio"
        )
    issuer = re.search(rf"\b{_heading('FROM')}[ \t]*\n\s*(.+)", text)
    return {
        "reference": reference[1], "issuer": issuer[1].strip() if issuer else "",
        "start": start, "end": end, "hours": hours, "rate_usd": rate, "warnings": warnings,
    }


def parse_invoice(data: bytes) -> dict:
    return parse_text(extract_text(data))
