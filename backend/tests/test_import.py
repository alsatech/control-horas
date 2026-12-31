from datetime import date

from app.invoice_pdf import parse_text

TEXT = """Invoice ABC0001
F R O M
Ana Ejemplo
S E R V I C E  P E R I O D
December 14, 2026 - December 19, 2026
Software development services – 45 hours × USD 16.00 (Dec
15–21, 2026)
Total $720.00
"""


def _body(**kw):
    return {"reference": "ABC0001", "start": "2026-12-14", "end": "2026-12-19", "project_id": 1,
            "total_hours": "45", "split": {"1": "25", "2": "20"}, "rate_usd": "16", "status": "sent", **kw}


def test_parse_reads_fields_and_warns_on_date_mismatch():
    got = parse_text(TEXT)
    assert (got["reference"], got["issuer"], got["hours"], got["rate_usd"]) == ("ABC0001", "Ana Ejemplo", 45, 16)
    assert (got["start"], got["end"]) == (date(2026, 12, 14), date(2026, 12, 19))
    assert len(got["warnings"]) == 1


def test_parse_takes_rate_from_total_when_the_item_has_none():
    got = parse_text(TEXT.replace(" × USD 16.00", ""))
    assert (got["hours"], got["rate_usd"]) == (45, 16)


def test_bad_file_and_permissions(client, admin, hector):
    headers = {**admin, "Content-Type": "application/pdf"}
    assert client.post("/api/invoices/pdf", headers=headers, content=b"not a pdf").status_code == 422
    assert client.post("/api/invoices/import", headers=hector, json=_body()).status_code == 403


def test_dry_run_saves_nothing(client, admin):
    r = client.post("/api/invoices/import", headers=admin, json=_body(dry_run=True))
    assert r.status_code == 200, r.text
    assert [float(p["generated"]) for p in r.json()["plan"]] == [25, 20]
    assert client.get("/api/invoices", headers=admin).json() == []


def test_uses_logged_hours_first_and_delete_removes_only_generated(client, admin):
    client.post("/api/entries", headers=admin, json={"project_id": 1, "work_date": "2026-12-15", "hours": "8"})
    r = client.post("/api/invoices/import", headers=admin, json=_body())
    assert r.status_code == 200, r.text
    assert [(float(p["logged"]), float(p["generated"])) for p in r.json()["plan"]] == [(8, 17), (0, 20)]
    inv = client.get("/api/invoices", headers=admin).json()[0]
    assert float(inv["hours"]) == 45 and "rate_usd" not in inv
    assert client.post("/api/invoices/import", headers=admin, json=_body()).status_code == 409
    assert client.delete(f"/api/invoices/{inv['id']}", headers=admin).status_code == 204
    left = client.get("/api/invoices/pending", headers=admin).json()
    assert [float(e["hours"]) for e in left] == [8]


def test_all_or_nothing_and_validation(client, admin):
    post = lambda **kw: client.post("/api/invoices/import", headers=admin, json=_body(**kw))
    assert post(split={"1": "25", "3": "20"}).status_code == 422  # viewer
    assert post(split={"1": "25"}).status_code == 422  # doesn't add up
    assert post(end="2027-01-02").status_code == 422  # future
    assert client.get("/api/invoices", headers=admin).json() == []
    assert client.get("/api/entries", headers=admin, params={"start": "2026-12-14", "end": "2026-12-19"}).json() == []


def test_payments_use_the_invoice_rate(client, admin):
    assert client.post("/api/invoices/import", headers=admin, json=_body()).status_code == 200
    client.post("/api/payments/pin", headers=admin, json={"password": "password-123", "pin": "123456"})
    token = client.post("/api/payments/unlock", headers=admin, json={"pin": "123456"}).json()["payments_token"]
    r = client.get("/api/payments/report", headers={**admin, "X-Payments-Token": token},
                   params={"start": "2026-12-14", "end": "2026-12-19"}).json()
    assert float(r["totals"]["incoming_usd"]) == 720
    assert {float(l["effective_rate_usd"]) for l in r["lines"]} == {16}
