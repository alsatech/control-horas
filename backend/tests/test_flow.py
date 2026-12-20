from datetime import timedelta

from app.weeks import today_local, week_bounds


def _entry(client, headers, hours="5", days_ago=0, project_id=1, **extra):
    d = today_local() - timedelta(days=days_ago)
    return client.post("/api/entries", headers=headers,
                       json={"project_id": project_id, "work_date": d.isoformat(), "hours": hours,
                             "description": "trabajo", **extra})


def _week():
    s, e = week_bounds(today_local())
    return {"start": s.isoformat(), "end": e.isoformat()}


def test_member_entry_is_pending_and_admin_entry_is_approved(client, admin, hector):
    assert _entry(client, hector).json()["status"] == "pending"
    assert _entry(client, admin).json()["status"] == "approved"


def test_member_cannot_self_approve_or_log_for_others(client, hector):
    r = _entry(client, hector, user_id=1)
    assert r.json()["user_id"] == 2  # user_id ignored for members
    assert client.post(f"/api/entries/{r.json()['id']}/approve", headers=hector).status_code == 403


def test_member_cannot_see_or_touch_others_entries(client, admin, hector):
    other = _entry(client, admin).json()["id"]
    assert client.patch(f"/api/entries/{other}", headers=hector, json={"hours": "1"}).status_code == 404
    assert client.delete(f"/api/entries/{other}", headers=hector).status_code == 404
    listed = client.get("/api/entries", headers=hector, params=_week()).json()
    assert all(e["user_id"] == 2 for e in listed)


def test_approved_is_locked_for_member_and_edit_resets_rejected(client, admin, hector):
    eid = _entry(client, hector).json()["id"]
    assert client.post(f"/api/entries/{eid}/reject", headers=admin, json={"reason": "falta detalle"}).json()["status"] == "rejected"
    r = client.patch(f"/api/entries/{eid}", headers=hector, json={"description": "con detalle"})
    assert r.json()["status"] == "pending" and r.json()["rejection_reason"] is None
    client.post(f"/api/entries/{eid}/approve", headers=admin)
    assert client.patch(f"/api/entries/{eid}", headers=hector, json={"hours": "2"}).status_code == 409
    assert client.delete(f"/api/entries/{eid}", headers=hector).status_code == 409


def test_approve_is_idempotent(client, admin, hector):
    eid = _entry(client, hector).json()["id"]
    assert client.post(f"/api/entries/{eid}/approve", headers=admin).status_code == 200
    assert client.post(f"/api/entries/{eid}/approve", headers=admin).status_code == 200
    assert client.post("/api/entries/approve-bulk", headers=admin, json={"ids": [eid]}).json()["approved"] == 0


def test_validation_rules(client, hector):
    assert _entry(client, hector, days_ago=-1).status_code == 422  # future
    assert _entry(client, hector, hours="0").status_code == 422
    assert _entry(client, hector, hours="20").status_code == 201
    assert _entry(client, hector, hours="5").status_code == 422  # > 24h that day


def test_viewer_only_sees_approved_and_no_money(client, admin, hector, carlos):
    approved = _entry(client, hector, hours="4").json()["id"]
    _entry(client, hector, hours="3")  # stays pending
    client.post(f"/api/entries/{approved}/approve", headers=admin)

    rep = client.get("/api/reports/hours", headers=carlos, params=_week()).json()
    assert float(rep["total_hours"]) == 4
    assert "bill_rate_usd" not in str(rep)
    assert client.get("/api/entries", headers=carlos).status_code == 403
    assert client.get("/api/users", headers=carlos).status_code == 403
    assert client.get("/api/reports/hours.csv", headers=carlos, params=_week()).status_code == 200
    pdf = client.get("/api/reports/hours.pdf", headers=carlos, params=_week())
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    prog = client.get("/api/reports/progress", headers=carlos).json()
    hector_row = next(p for p in prog["people"] if p["name"] == "Héctor")
    assert float(hector_row["pending_hours"]) == 0


def test_inactive_user_loses_access(client, admin, hector):
    client.patch("/api/users/2", headers=admin, json={"is_active": False})
    assert client.get("/api/auth/me", headers=hector).status_code == 401


def test_admin_cannot_demote_self(client, admin):
    assert client.patch("/api/users/1", headers=admin, json={"role": "member"}).status_code == 422
    assert client.patch("/api/users/1", headers=admin, json={"is_active": False}).status_code == 422


def test_nobody_else_can_become_superadmin(client, admin):
    r = client.post("/api/users", headers=admin, json={"email": "x@x.com", "name": "X", "password": "password-123", "role": "superadmin"})
    assert r.status_code == 422
    assert client.patch("/api/users/3", headers=admin, json={"role": "superadmin"}).status_code == 422


def test_users_endpoint_never_exposes_money(client, admin):
    body = client.get("/api/users", headers=admin).text
    assert "bill_rate" not in body and "monthly_pay" not in body and "pin" not in body


def test_superadmin_logs_hours_for_member(client, admin, hector):
    r = _entry(client, admin, user_id=2)
    assert r.status_code == 201
    assert r.json()["user_id"] == 2
    assert r.json()["status"] == "approved"
    listed = client.get("/api/entries", headers=hector).json()
    assert [e["id"] for e in listed] == [r.json()["id"]]
