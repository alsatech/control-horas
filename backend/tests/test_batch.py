from datetime import timedelta
from decimal import Decimal

from app.routers.entries import split_hours
from app.weeks import today_local, week_bounds


def _last_week():
    mon, _ = week_bounds(today_local() - timedelta(days=7))
    return mon


def _batch(client, headers, start, end, total, weekdays=None, **extra):
    body = {"project_id": 1, "start": start.isoformat(), "end": end.isoformat(), "total_hours": str(total), **extra}
    if weekdays is not None:
        body["weekdays"] = weekdays
    return client.post("/api/entries/batch", headers=headers, json=body)


def test_split_always_adds_up():
    assert split_hours(Decimal(30), 6) == [Decimal(5)] * 6
    assert split_hours(Decimal(10), 3) == [Decimal("3.50"), Decimal("3.25"), Decimal("3.25")]
    parts = split_hours(Decimal("7.33"), 4)
    assert sum(parts) == Decimal("7.33")


def test_30_hours_monday_to_saturday(client, hector):
    mon = _last_week()
    r = _batch(client, hector, mon, mon + timedelta(days=6), 30)  # default Mon–Sat
    assert r.status_code == 201, r.text
    rows = r.json()
    assert len(rows) == 6 and all(float(e["hours"]) == 5 for e in rows)
    assert len({e["batch_id"] for e in rows}) == 1
    assert all(e["status"] == "pending" for e in rows)
    assert {e["work_date"] for e in rows} == {(mon + timedelta(days=i)).isoformat() for i in range(6)}


def test_custom_weekdays_and_admin_auto_approved(client, admin):
    mon = _last_week()
    rows = _batch(client, admin, mon, mon + timedelta(days=6), 20, weekdays=[0, 1, 2, 3, 4]).json()
    assert len(rows) == 5 and all(e["status"] == "approved" for e in rows)


def test_batch_validations(client, hector):
    mon = _last_week()
    assert _batch(client, hector, mon, today_local() + timedelta(days=1), 10).status_code == 422  # future
    assert _batch(client, hector, mon, mon + timedelta(days=40), 10).status_code == 422          # > 31 days
    assert _batch(client, hector, mon + timedelta(days=6), mon + timedelta(days=6), 5, weekdays=[0]).status_code == 422  # no days
    assert _batch(client, hector, mon, mon, 30).status_code == 422                                # 30 h in 1 day


def test_batch_is_all_or_nothing(client, hector):
    mon = _last_week()
    tue = mon + timedelta(days=1)
    client.post("/api/entries", headers=hector, json={"project_id": 1, "work_date": tue.isoformat(), "hours": "22"})
    r = _batch(client, hector, mon, mon + timedelta(days=2), 15)  # 5 h on Tue would make 27
    assert r.status_code == 422 and "martes" in r.json()["detail"]
    listed = client.get("/api/entries", headers=hector, params={"start": mon.isoformat(), "end": (mon + timedelta(days=6)).isoformat()}).json()
    assert len(listed) == 1  # nothing from the failed batch was saved


def test_delete_and_review_batch(client, admin, hector, carlos):
    mon = _last_week()
    rows = _batch(client, hector, mon, mon + timedelta(days=5), 30).json()
    bid, ids = rows[0]["batch_id"], [e["id"] for e in rows]
    assert client.post("/api/entries/batch", headers=carlos, json={"project_id": 1, "start": mon.isoformat(), "end": mon.isoformat(), "total_hours": "1"}).status_code == 403
    assert client.delete(f"/api/entries/batch/{bid}", headers=carlos).status_code == 403
    assert client.post("/api/entries/reject-bulk", headers=hector, json={"ids": ids, "reason": "x"}).status_code == 403
    assert client.post("/api/entries/approve-bulk", headers=admin, json={"ids": ids[:1]}).json()["approved"] == 1
    assert client.delete(f"/api/entries/batch/{bid}", headers=hector).status_code == 409  # one day approved
    assert client.post("/api/entries/reject-bulk", headers=admin, json={"ids": ids, "reason": "revisar"}).json()["rejected"] == 5
    assert client.delete(f"/api/entries/batch/{bid}", headers=admin).status_code == 204


def test_member_cannot_delete_others_batch(client, admin, hector):
    mon = _last_week()
    bid = _batch(client, admin, mon, mon + timedelta(days=1), 4).json()[0]["batch_id"]
    assert client.delete(f"/api/entries/batch/{bid}", headers=hector).status_code == 404
