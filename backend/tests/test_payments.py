from datetime import date
from decimal import Decimal

from app.routers.payments import prorated_monthly
from app.weeks import today_local, week_bounds

from .conftest import PW

PIN = "482915"


def _set_pin(client, admin):
    return client.post("/api/payments/pin", headers=admin, json={"password": PW, "pin": PIN})


def _unlock(client, admin, pin=PIN):
    return client.post("/api/payments/unlock", headers=admin, json={"pin": pin})


def _paid(client, admin):
    _set_pin(client, admin)
    token = _unlock(client, admin).json()["payments_token"]
    return {**admin, "X-Payments-Token": token}


# --- math ---

def test_full_month_is_exactly_the_monthly_pay():
    assert prorated_monthly(Decimal(16000), date(2027, 1, 1), date(2027, 1, 31)) == Decimal(16000)
    assert prorated_monthly(Decimal(16000), date(2027, 2, 1), date(2027, 2, 28)) == Decimal(16000)
    # A year is exactly 12 payments.
    assert prorated_monthly(Decimal(16000), date(2027, 1, 1), date(2027, 12, 31)) == Decimal(192000)


def test_profit_is_billed_minus_monthly_pay(client, admin, hector):
    d = today_local().isoformat()
    eid = client.post("/api/entries", headers=hector, json={"project_id": 1, "work_date": d, "hours": "10"}).json()["id"]
    client.post(f"/api/entries/{eid}/approve", headers=admin)
    _invoice(client, admin)
    h = _paid(client, admin)
    s, e = week_bounds(today_local())
    r = client.get("/api/payments/report", headers=h, params={"start": s.isoformat(), "end": e.isoformat(), "fx": "17.50"}).json()
    hl = next(l for l in r["lines"] if l["name"] == "Héctor")
    assert float(hl["billed_usd"]) == 150                                     # 10 h × 15 USD
    assert float(hl["billed_mxn"]) == 2625                                    # × 17.50
    assert float(hl["profit_mxn"]) == round(2625 - float(hl["payout_mxn"]), 2)
    # Projection: 30 h/week × 52/12 = 130 h/month → 1,950 USD → 34,125 MXN − 16,000 = 18,125
    assert float(hl["projection"]["hours_per_month"]) == 130
    assert float(hl["projection"]["profit_mxn"]) == 18125


# --- security ---

def test_only_superadmin_reaches_payments(client, hector, carlos):
    for who in (hector, carlos):
        assert client.get("/api/payments/status", headers=who).status_code == 403
        assert client.post("/api/payments/unlock", headers=who, json={"pin": PIN}).status_code == 403
        assert client.get("/api/payments/report", headers=who).status_code == 403


def test_report_requires_pin_unlock(client, admin):
    assert client.get("/api/payments/report", headers=admin).status_code == 403
    assert client.get("/api/payments/rates", headers=admin).status_code == 403
    assert _unlock(client, admin).status_code == 409  # no PIN yet
    assert client.get("/api/payments/report", headers=_paid(client, admin)).status_code == 200


def test_setting_pin_requires_password(client, admin):
    r = client.post("/api/payments/pin", headers=admin, json={"password": "wrong-password", "pin": PIN})
    assert r.status_code == 403
    assert client.post("/api/payments/pin", headers=admin, json={"password": PW, "pin": "12"}).status_code == 422


def test_pin_locks_after_five_failures(client, admin):
    _set_pin(client, admin)
    codes = [_unlock(client, admin, "000000").status_code for _ in range(5)]
    assert codes == [403, 403, 403, 403, 423]
    assert _unlock(client, admin).status_code == 423  # even the right PIN while locked


def test_tokens_cannot_be_swapped(client, admin):
    h = _paid(client, admin)
    # A session token is not a payments token…
    assert client.get("/api/payments/report", headers={**admin, "X-Payments-Token": admin["Authorization"][7:]}).status_code == 403
    # …and a payments token is not a session token.
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer " + h["X-Payments-Token"]}).status_code == 401


def test_rates_edit_and_no_cache(client, admin):
    h = _paid(client, admin)
    r = client.patch("/api/payments/rates/2", headers=h, json={"bill_rate_usd": "15", "monthly_pay_mxn": "16000"})
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert client.patch("/api/payments/rates/3", headers=h, json={"bill_rate_usd": "1"}).status_code == 404  # viewer


def test_pay_start_date_prorates_first_month(client, admin):
    h = _paid(client, admin)
    month = {"start": "2026-11-01", "end": "2026-11-30"}
    full = client.get("/api/payments/report", headers=h, params=month).json()
    assert float(next(l for l in full["lines"] if l["name"] == "Héctor")["payout_mxn"]) == 16000
    client.patch("/api/payments/rates/2", headers=h, json={"pay_start_date": "2026-11-16"})
    half = client.get("/api/payments/report", headers=h, params=month).json()
    assert float(next(l for l in half["lines"] if l["name"] == "Héctor")["payout_mxn"]) == 8000  # 15 of 30 days


# --- taxes ---

def _approved_hours(client, admin, hector, days, hours="8"):
    """Approved entries for Héctor (and, self-approved, for the admin) on each day."""
    for d in days:
        body = {"project_id": 1, "work_date": d.isoformat(), "hours": hours}
        eid = client.post("/api/entries", headers=hector, json=body).json()["id"]
        assert client.post(f"/api/entries/{eid}/approve", headers=admin).status_code == 200
        assert client.post("/api/entries", headers=admin, json=body).status_code == 201


def _invoice(client, admin, ref="INV-1", status="sent"):
    """Put every pending-to-bill entry on one invoice."""
    ids = [e["id"] for e in client.get("/api/invoices/pending", headers=admin).json()]
    r = client.post("/api/invoices", headers=admin, json={"reference": ref, "entry_ids": ids, "status": status})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _totals(client, h, start, end):
    r = client.get("/api/payments/report", headers=h, params={"start": start, "end": end, "fx": "17.50"})
    assert r.status_code == 200, r.text
    keys = ("incoming_mxn", "taxes_mxn", "payout_mxn", "net_profit_mxn")
    return r.json(), [Decimal(str(r.json()["totals"][k])) for k in keys]


def test_taxes_typical_month(client, admin, hector):
    _approved_hours(client, admin, hector, [date(2026, 11, d) for d in range(2, 22)])  # 20 days each
    _invoice(client, admin)
    client.post("/api/entries", headers=hector, json={"project_id": 1, "work_date": "2026-11-25", "hours": "8"})  # pending
    data, totals = _totals(client, _paid(client, admin), "2026-11-01", "2026-11-30")
    assert Decimal(str(data["tax_rate"])) == Decimal("0.12")
    # 2 people × 160 h × 15 USD × 17.50 = 84,000; 12 % = 10,080; minus 16,000
    assert totals == [Decimal("84000.00"), Decimal("10080.00"), Decimal("16000.00"), Decimal("57920.00")]


def test_taxes_one_week_rounds_only_the_result(client, admin, hector):
    _approved_hours(client, admin, hector, [date(2026, 11, d) for d in range(2, 7)], hours="6")
    _invoice(client, admin)
    _, totals = _totals(client, _paid(client, admin), "2026-11-02", "2026-11-08")
    # 60 h × 15 × 17.50 = 15,750; taxes 1,890; pay 16,000 × 7/30 = 3,733.333…
    assert totals == [Decimal("15750.00"), Decimal("1890.00"), Decimal("3733.33"), Decimal("10126.67")]


def test_zero_tax_rate(client, admin, hector):
    _approved_hours(client, admin, hector, [date(2026, 11, 2)])
    _invoice(client, admin)
    h = _paid(client, admin)
    assert client.patch("/api/payments/settings", headers=h, json={"tax_rate": "0"}).status_code == 200
    data, totals = _totals(client, h, "2026-11-01", "2026-11-30")
    assert Decimal(str(data["tax_rate"])) == 0
    assert totals == [Decimal("4200.00"), Decimal("0.00"), Decimal("16000.00"), Decimal("-11800.00")]


def test_tax_rate_requires_pin_and_is_validated(client, admin, hector, carlos):
    for who in (admin, hector, carlos):  # admin without the PIN token is rejected too
        assert client.get("/api/payments/settings", headers=who).status_code == 403
        assert client.patch("/api/payments/settings", headers=who, json={"tax_rate": "0"}).status_code == 403
    h = _paid(client, admin)
    for bad in ("-0.01", "1.01", "0.12345", None):
        assert client.patch("/api/payments/settings", headers=h, json={"tax_rate": bad}).status_code == 422
    r = client.patch("/api/payments/settings", headers=h, json={"tax_rate": "0.16"})
    assert r.headers["cache-control"] == "no-store"
    assert Decimal(str(client.get("/api/payments/settings", headers=h).json()["tax_rate"])) == Decimal("0.16")


def test_only_sent_and_paid_invoices_count(client, admin, hector):
    _approved_hours(client, admin, hector, [date(2026, 11, 2)])  # 8 h each
    h = _paid(client, admin)
    month = {"start": "2026-11-01", "end": "2026-11-30", "fx": "17.50"}

    def report():
        d = client.get("/api/payments/report", headers=h, params=month).json()
        line = next(l for l in d["lines"] if l["name"] == "Héctor")
        t = d["totals"]
        return float(line["hours"]), line["invoices"], float(t["paid_mxn"]), float(t["pending_mxn"])

    client.patch("/api/payments/rates/1", headers=h, json={"bill_rate_usd": "15"})
    assert report()[:2] == (0, [])                       # approved but not invoiced
    inv = _invoice(client, admin, status="draft")
    assert report()[:2] == (0, [])                       # draft
    for status, paid, pending in (("sent", 0, 4200), ("paid", 4200, 0)):
        client.patch(f"/api/invoices/{inv}", headers=admin, json={"status": status})
        hrs, invoices, got_paid, got_pending = report()
        assert hrs == 8 and invoices[0]["status"] == status
        assert (got_paid, got_pending) == (paid, pending)  # 2 × 8 h × 15 USD × 17.50
