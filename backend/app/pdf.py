import io
from decimal import Decimal

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

INK = colors.HexColor("#1f2933")
MUTED = colors.HexColor("#616e7c")
LINE = colors.HexColor("#d9dee5")
HEAD_BG = colors.HexColor("#eef1f5")


def _h(x: Decimal) -> str:
    return f"{Decimal(x):.2f}"


def _description(e: dict) -> str:
    text = e["description"].replace("&", "&amp;").replace("<", "&lt;") or "—"
    if e["commit_sha"]:
        url = f"https://github.com/{e['repo']}/commit/{e['commit_sha']}"
        text += f'<br/><a href="{url}" color="#616e7c">{e["repo"].split("/")[-1]}@{e["commit_sha"][:7]}</a>'
    return text


def _table(rows, widths, num_col, bold_last=False):
    t = Table(rows, colWidths=widths, repeatRows=1)
    style = [
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9),
        ("FONT", (0, 1), (-1, -1), "Helvetica", 9),
        ("TEXTCOLOR", (0, 0), (-1, -1), INK),
        ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG),
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("ALIGN", (num_col, 0), (num_col, -1), "RIGHT"),
    ]
    if bold_last:
        style.append(("FONT", (0, -1), (-1, -1), "Helvetica-Bold", 9))
    t.setStyle(TableStyle(style))
    return t


def build_hours_pdf(report: dict) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=letter, leftMargin=0.7 * inch, rightMargin=0.7 * inch, topMargin=0.7 * inch, bottomMargin=0.7 * inch,
        title=f"Reporte de horas {report['start']} a {report['end']}",
    )
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Heading1"], fontSize=16, textColor=INK, spaceAfter=2)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=11.5, textColor=INK, spaceBefore=12, spaceAfter=6)
    sub = ParagraphStyle("sub", parent=ss["Normal"], fontSize=9.5, textColor=MUTED)
    cell = ParagraphStyle("cell", parent=ss["Normal"], fontSize=8.5, leading=10.5, textColor=INK)

    story = [
        Paragraph("Reporte de horas trabajadas", h1),
        Paragraph(f"Del {report['start']:%d/%m/%Y} al {report['end']:%d/%m/%Y} · Solo horas aprobadas", sub),
        Spacer(1, 6),
        Paragraph("Resumen por persona y proyecto", h2),
    ]

    rows = [["Persona", "Proyecto", "Horas"]]
    for u in report["users"]:
        for i, p in enumerate(u["projects"]):
            rows.append([u["name"] if i == 0 else "", p["name"], _h(p["hours"])])
        rows.append(["", f"Total {u['name']}", _h(u["total_hours"])])
    rows.append(["Total", "", _h(report["total_hours"])])
    story.append(_table(rows, [2.2 * inch, 3.3 * inch, 1.3 * inch], 2, bold_last=True))

    story.append(Paragraph("Detalle", h2))
    detail = [["Fecha", "Persona", "Proyecto", "Horas", "Descripción"]]
    for e in report["entries"]:
        detail.append([
            e["work_date"].strftime("%d/%m/%Y"), e["user_name"], e["project_name"], _h(e["hours"]),
            Paragraph(_description(e), cell),
        ])
    if len(detail) == 1:
        detail.append(["—", "", "", "", "Sin horas aprobadas en este periodo"])
    story.append(_table(detail, [0.85 * inch, 1.0 * inch, 1.65 * inch, 0.6 * inch, 2.7 * inch], 3))

    doc.build(story)
    return buf.getvalue()
