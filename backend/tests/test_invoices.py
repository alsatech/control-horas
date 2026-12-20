from datetime import datetime

from app.weeks import today_local


def _approved_batch(client, admin, hector, hours="40"):
    """Héctor logs a range, the admin approves it. Returns the entry ids."""
    today = today_local()
    r = client.post("/api/entries/batch", headers=hector, json={
        "project_id": 1, "start": (today.replace(day=1)).isoformat(), "end": today.isoformat(),
        "total_hours": hours, "weekdays": [0, 1, 2, 3, 4, 5, 6],
    })
    assert r.status_code == 201, r.text
    ids = [e["id"] for e in r.json()]
    assert client.post("/api/entries/approve-bulk", headers=admin, json={"ids": ids}).status_code == 200
    return ids


def _create(client, admin, ids, ref="INV-001", **kw):
    return client.post("/api/invoices", headers=admin, json={"reference": ref, "entry_ids": ids, **kw})


def test_only_superadmin(client, hector, carlos):
    for who in (hector, carlos):
        assert client.get("/api/invoices", headers=who).status_code == 403
        assert client.get("/api/invoices/pending", headers=who).status_code == 403
        assert client.post("/api/invoices", headers=who, json={"reference": "x", "entry_ids": [1]}).status_code == 403


def test_pending_lists_only_approved_uninvoiced(client, admin, hector):
    ids = _approved_batch(client, admin, hector)
    today = today_local().isoformat()
    client.post("/api/entries", headers=hector, json={"project_id": 1, "work_date": today, "hours": "1"})  # pending
    pend = client.get("/api/invoices/pending", headers=admin).json()
    assert {e["id"] for e in pend} == set(ids)
    assert _create(client, admin, ids).status_code == 201
    assert client.get("/api/invoices/pending", headers=admin).json() == []


def test_create_marks_sent_and_totals(client, admin, hector):
    ids = _approved_batch(client, admin, hector, "40")
    r = _create(client, admin, ids, status="sent")
    assert r.status_code == 201
    inv = r.json()
    assert inv["status"] == "sent" and inv["sent_at"] and inv["paid_at"] is None
    assert float(inv["hours"]) == 40 and inv["by_person"][0]["name"] == "Héctor"
    assert len(inv["entries"]) == len(ids)


def test_hours_cannot_be_billed_twice(client, admin, hector):
    ids = _approved_batch(client, admin, hector)
    assert _create(client, admin, ids).status_code == 201
    r = _create(client, admin, ids, ref="INV-002")
    assert r.status_code == 409
    # the failed attempt left nothing behind
    assert [i["reference"] for i in client.get("/api/invoices", headers=admin).json()] == ["INV-001"]


def test_partial_overlap_saves_nothing(client, admin, hector):
    ids = _approved_batch(client, admin, hector)
    assert _create(client, admin, ids[:2]).status_code == 201
    assert _create(client, admin, ids[1:], ref="INV-002").status_code == 409
    assert len(client.get("/api/invoices/pending", headers=admin).json()) == len(ids) - 2


def test_pending_hours_cannot_be_invoiced(client, admin, hector):
    eid = client.post("/api/entries", headers=hector, json={"project_id": 1, "work_date": today_local().isoformat(), "hours": "2"}).json()["id"]
    assert _create(client, admin, [eid]).status_code == 409


def test_duplicate_reference(client, admin, hector):
    ids = _approved_batch(client, admin, hector)
    assert _create(client, admin, ids[:1]).status_code == 201
    assert _create(client, admin, ids[1:2]).status_code == 409


def test_status_flow_and_stamps(client, admin, hector):
    ids = _approved_batch(client, admin, hector)
    inv = _create(client, admin, ids).json()
    assert inv["status"] == "draft" and inv["sent_at"] is None
    r = client.patch(f"/api/invoices/{inv['id']}", headers=admin, json={"status": "sent"}).json()
    assert r["status"] == "sent" and r["sent_at"]
    sent_at = r["sent_at"]
    r = client.patch(f"/api/invoices/{inv['id']}", headers=admin, json={"status": "paid"}).json()
    assert r["status"] == "paid" and r["paid_at"] and datetime.fromisoformat(r["sent_at"]) == datetime.fromisoformat(sent_at)
    r = client.patch(f"/api/invoices/{inv['id']}", headers=admin, json={"status": "sent"}).json()
    assert r["paid_at"] is None and datetime.fromisoformat(r["sent_at"]) == datetime.fromisoformat(sent_at)
    r = client.patch(f"/api/invoices/{inv['id']}", headers=admin, json={"status": "draft"}).json()
    assert r["sent_at"] is None


def test_invoiced_entries_are_frozen(client, admin, hector):
    ids = _approved_batch(client, admin, hector)
    inv = _create(client, admin, ids).json()
    assert client.patch(f"/api/entries/{ids[0]}", headers=admin, json={"hours": "1"}).status_code == 409
    assert client.delete(f"/api/entries/{ids[0]}", headers=admin).status_code == 409
    batch = client.get("/api/entries", headers=admin, params={"status": "approved"}).json()[0]["batch_id"]
    assert client.delete(f"/api/entries/batch/{batch}", headers=admin).status_code == 409
    # deleting the invoice releases them
    assert client.delete(f"/api/invoices/{inv['id']}", headers=admin).status_code == 204
    assert client.patch(f"/api/entries/{ids[0]}", headers=admin, json={"hours": "1"}).status_code == 200
    assert len(client.get("/api/invoices/pending", headers=admin).json()) == len(ids)


def test_paid_invoice_cannot_be_deleted(client, admin, hector):
    ids = _approved_batch(client, admin, hector)
    inv = _create(client, admin, ids, status="sent").json()
    client.patch(f"/api/invoices/{inv['id']}", headers=admin, json={"status": "paid"})
    assert client.delete(f"/api/invoices/{inv['id']}", headers=admin).status_code == 409
    assert client.delete("/api/invoices/9999", headers=admin).status_code == 404


def test_invoice_by_hours_per_person_takes_oldest_and_splits(client, admin, hector):
    _approved_batch(client, admin, hector, "4")
    for d in ("2026-10-01", "2026-10-02"):
        client.post("/api/entries", headers=admin, json={"project_id": 1, "work_date": d, "hours": "8"})
    ids = {e["user_name"]: e["user_id"] for e in client.get("/api/invoices/pending", headers=admin).json()}
    me, him = str(ids["Alfredo"]), str(ids["Héctor"])
    new = lambda ref, **kw: client.post("/api/invoices", headers=admin, json={"reference": ref, **kw})
    assert new("A").status_code == 422
    # One person short: nothing is saved for anyone.
    assert new("A", hours={me: "10", him: "5"}).status_code == 422
    assert client.get("/api/invoices", headers=admin).json() == []
    r = new("A", hours={me: "10.5", him: "3"})
    assert r.status_code == 201, r.text
    assert {p["name"]: float(p["hours"]) for p in r.json()["by_person"]} == {"Alfredo": 10.5, "Héctor": 3}
    mine = [(e["work_date"], float(e["hours"])) for e in r.json()["entries"] if e["user_name"] == "Alfredo"]
    assert mine == [("2026-10-01", 8), ("2026-10-02", 2.5)]
    left = client.get("/api/invoices/pending", headers=admin).json()
    assert sum(float(e["hours"]) for e in left) == 6.5
