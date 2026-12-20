"""Pruebas de aceptación por rol.

1. Carlos (viewer): solo reportes; descarga horas de Héctor, Corpus y Alfredo juntas o por separado,
   con fechas y commits.
2. Héctor y Corpus (member): solo registrar sus horas (por día o por rango).
3. Alfredo (superadmin): acceso a todos los módulos.
"""

from datetime import timedelta

import pytest

from app import github
from app.config import get_settings
from app.weeks import today_local, week_bounds

from .conftest import PW, login

REPO = "alsatech/control-horas"
SHA = "a1b2c3d" + "0" * 33


@pytest.fixture()
def gh(monkeypatch):
    """GitHub 'activo': los commits se validan y quedan guardados."""
    monkeypatch.setattr(get_settings(), "GITHUB_TOKEN", "t")
    monkeypatch.setattr(get_settings(), "GITHUB_REPO_OWNER", "alsatech")

    def fake(path):
        if path.startswith("/user/repos"):
            return [{"full_name": REPO, "owner": {"login": "alsatech"}}]
        return {"sha": SHA} if path == f"/repos/{REPO}/commits/a1b2c3d" else None

    monkeypatch.setattr(github, "_get", fake)


def _monday():
    mon, _ = week_bounds(today_local() - timedelta(days=7))
    return mon


def _ids(client, admin):
    return {u["name"]: u["id"] for u in client.get("/api/users", headers=admin).json()}


@pytest.fixture()
def corpus(client, admin):
    r = client.post("/api/users", headers=admin, json={
        "email": "corpus@x.com", "name": "Corpus", "password": PW, "role": "member"})
    assert r.status_code == 201, r.text
    return login(client, "corpus@x.com")


@pytest.fixture()
def team(client, admin, hector, corpus, gh):
    """Héctor, Corpus y Alfredo con horas aprobadas y su commit, en fechas distintas."""
    mon = _monday()
    commit = {"repo": REPO, "commit": "a1b2c3d"}
    rows = {}
    for who, headers, day, project, hours in (
        ("Héctor", hector, mon, 1, "2"),
        ("Corpus", corpus, mon + timedelta(days=1), 2, "3"),
        ("Alfredo", admin, mon + timedelta(days=2), 1, "4"),
    ):
        r = client.post("/api/entries", headers=headers, json={
            "project_id": project, "work_date": day.isoformat(), "hours": hours,
            "description": f"trabajo de {who}", **commit})
        assert r.status_code == 201, r.text
        rows[who] = r.json()
        if r.json()["status"] != "approved":
            assert client.post(f"/api/entries/{r.json()['id']}/approve", headers=admin).status_code == 200
    return {"mon": mon, "ids": _ids(client, admin), "rows": rows}


def _range(team):
    return {"start": team["mon"].isoformat(), "end": (team["mon"] + timedelta(days=6)).isoformat()}


# ───────────────────────── 1. Carlos (viewer) ─────────────────────────

def test_carlos_ve_todas_las_horas_juntas_con_fechas_y_commits(client, carlos, team):
    r = client.get("/api/reports/hours", headers=carlos, params=_range(team))
    assert r.status_code == 200, r.text
    data = r.json()
    assert {u["name"] for u in data["users"]} == {"Héctor", "Corpus", "Alfredo"}
    assert float(data["total_hours"]) == 9
    assert {e["work_date"] for e in data["entries"]} == {
        team["mon"].isoformat(), (team["mon"] + timedelta(days=1)).isoformat(),
        (team["mon"] + timedelta(days=2)).isoformat()}
    assert all(e["commit_sha"] == SHA and e["repo"] == REPO for e in data["entries"])


def test_carlos_descarga_csv_y_pdf_de_todos(client, carlos, team):
    csv = client.get("/api/reports/hours.csv", headers=carlos, params=_range(team))
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
    body = csv.content.decode("utf-8-sig")
    for name in ("Héctor", "Corpus", "Alfredo"):
        assert name in body
    assert SHA in body and team["mon"].isoformat() in body

    pdf = client.get("/api/reports/hours.pdf", headers=carlos, params=_range(team))
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


@pytest.mark.parametrize("who", ["Héctor", "Corpus", "Alfredo"])
def test_carlos_descarga_por_separado(client, carlos, team, who):
    """Filtrar por persona (user_id) en el reporte, el CSV y el PDF."""
    params = {**_range(team), "user_id": team["ids"][who]}
    data = client.get("/api/reports/hours", headers=carlos, params=params).json()
    assert [u["name"] for u in data["users"]] == [who]
    assert {e["user_name"] for e in data["entries"]} == {who}

    body = client.get("/api/reports/hours.csv", headers=carlos, params=params).content.decode("utf-8-sig")
    assert who in body
    assert all(other not in body for other in ("Héctor", "Corpus", "Alfredo") if other != who)

    assert client.get("/api/reports/hours.pdf", headers=carlos, params=params).content.startswith(b"%PDF")


def test_carlos_filtra_por_fechas(client, carlos, team):
    day = (team["mon"] + timedelta(days=1)).isoformat()  # solo el día de Corpus
    data = client.get("/api/reports/hours", headers=carlos, params={"start": day, "end": day}).json()
    assert [u["name"] for u in data["users"]] == ["Corpus"]
    assert float(data["total_hours"]) == 3


def test_carlos_no_ve_horas_pendientes(client, carlos, hector, gh):
    day = _monday().isoformat()
    client.post("/api/entries", headers=hector, json={
        "project_id": 1, "work_date": day, "hours": "5", "repo": REPO, "commit": "a1b2c3d"})
    data = client.get("/api/reports/hours", headers=carlos, params={"start": day, "end": day}).json()
    assert float(data["total_hours"]) == 0


def test_carlos_solo_tiene_reportes(client, carlos, team):
    entry_id = team["rows"]["Héctor"]["id"]
    forbidden = [
        ("get", "/api/entries"),
        ("post", "/api/entries"),
        ("post", "/api/entries/batch"),
        ("patch", f"/api/entries/{entry_id}"),
        ("delete", f"/api/entries/{entry_id}"),
        ("post", f"/api/entries/{entry_id}/approve"),
        ("post", f"/api/entries/{entry_id}/reject"),
        ("get", "/api/github/repos"),
        ("get", "/api/users"),
        ("post", "/api/users"),
        ("post", "/api/projects"),
        ("get", "/api/invoices"),
        ("get", "/api/payments/status"),
        ("get", "/api/payments/rates"),
        ("get", "/api/payments/report"),
    ]
    for method, path in forbidden:
        r = getattr(client, method)(path, headers=carlos, **({"json": {}} if method in ("post", "patch") else {}))
        assert r.status_code == 403, f"{method.upper()} {path} -> {r.status_code}"


# ───────────────────── 2. Héctor y Corpus (member) ─────────────────────

@pytest.mark.parametrize("who", ["hector", "corpus"])
def test_member_agrega_horas_por_dia(client, request, admin, gh, who):
    headers = request.getfixturevalue(who)
    day = _monday().isoformat()
    r = client.post("/api/entries", headers=headers, json={
        "project_id": 1, "work_date": day, "hours": "6", "description": "x", "repo": REPO, "commit": "a1b2c3d"})
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "pending" and r.json()["commit_sha"] == SHA


@pytest.mark.parametrize("who", ["hector", "corpus"])
def test_member_agrega_horas_por_rango(client, request, admin, gh, who):
    headers = request.getfixturevalue(who)
    mon = _monday()
    r = client.post("/api/entries/batch", headers=headers, json={
        "project_id": 1, "start": mon.isoformat(), "end": (mon + timedelta(days=5)).isoformat(),
        "total_hours": "30", "repo": REPO, "commit": "a1b2c3d"})
    assert r.status_code == 201, r.text
    assert len(r.json()) == 6 and all(float(e["hours"]) == 5 for e in r.json())


def test_member_solo_ve_y_registra_lo_suyo(client, hector, corpus, admin, gh):
    ids = _ids(client, admin)
    day = _monday().isoformat()
    # Intenta registrar a nombre de Corpus: se guarda a su propio nombre.
    r = client.post("/api/entries", headers=hector, json={
        "project_id": 1, "work_date": day, "hours": "2", "user_id": ids["Corpus"],
        "repo": REPO, "commit": "a1b2c3d"})
    assert r.status_code == 201 and r.json()["user_id"] == ids["Héctor"]
    assert client.get("/api/entries", headers=corpus, params={"start": day, "end": day}).json() == []


def test_member_no_puede_aprobar_ni_administrar(client, hector, team):
    entry_id = team["rows"]["Corpus"]["id"]
    forbidden = [
        ("post", f"/api/entries/{entry_id}/approve"),
        ("post", f"/api/entries/{entry_id}/reject"),
        ("patch", f"/api/entries/{entry_id}"),   # horas de otra persona
        ("delete", f"/api/entries/{entry_id}"),
        ("get", "/api/users"),
        ("post", "/api/users"),
        ("post", "/api/projects"),
        ("get", "/api/invoices"),
        ("get", "/api/payments/status"),
        ("get", "/api/payments/report"),
    ]
    for method, path in forbidden:
        r = getattr(client, method)(path, headers=hector, **({"json": {}} if method in ("post", "patch") else {}))
        assert r.status_code in (403, 404), f"{method.upper()} {path} -> {r.status_code}"


def test_member_no_tiene_acceso_a_reportes(client, hector, team):
    """Regla pedida: Héctor y Corpus solo registran horas (sin módulo de reportes)."""
    for path in ("/api/reports/hours", "/api/reports/hours.csv", "/api/reports/hours.pdf", "/api/reports/progress"):
        assert client.get(path, headers=hector, params=_range(team)).status_code == 403, path


# ─────────────────────── 3. Alfredo (superadmin) ───────────────────────

def test_alfredo_accede_a_todos_los_modulos(client, admin, team):
    entry_id = team["rows"]["Héctor"]["id"]
    for path in ("/api/entries", "/api/users", "/api/projects", "/api/invoices", "/api/invoices/pending",
                 "/api/payments/status",
                 "/api/reports/hours", "/api/reports/hours.csv", "/api/reports/hours.pdf",
                 "/api/reports/progress", "/api/github/repos"):
        r = client.get(path, headers=admin, params=_range(team) if "reports" in path else None)
        assert r.status_code == 200, f"GET {path} -> {r.status_code}"

    # Pagos: además del rol, exige el PIN (protección intencional).
    assert client.get("/api/payments/rates", headers=admin).status_code == 403
    assert client.post("/api/payments/pin", headers=admin, json={"password": PW, "pin": "123456"}).status_code == 204
    token = client.post("/api/payments/unlock", headers=admin, json={"pin": "123456"}).json()["payments_token"]
    unlocked = {**admin, "X-Payments-Token": token}
    for path in ("/api/payments/rates", "/api/payments/settings", "/api/payments/report"):
        assert client.get(path, headers=unlocked).status_code == 200, path
    assert client.patch(f"/api/entries/{entry_id}", headers=admin, json={"hours": "2.5"}).status_code == 200


def test_alfredo_aprueba_y_rechaza(client, admin, hector, gh):
    day = _monday().isoformat()
    ids = []
    for _ in range(2):
        day = (_monday() + timedelta(days=len(ids))).isoformat()
        r = client.post("/api/entries", headers=hector, json={
            "project_id": 1, "work_date": day, "hours": "1", "repo": REPO, "commit": "a1b2c3d"})
        ids.append(r.json()["id"])
    assert client.post(f"/api/entries/{ids[0]}/approve", headers=admin).json()["status"] == "approved"
    r = client.post(f"/api/entries/{ids[1]}/reject", headers=admin, json={"reason": "falta detalle"})
    assert r.status_code == 200 and r.json()["status"] == "rejected"


def test_alfredo_administra_usuarios_y_proyectos(client, admin):
    assert client.post("/api/projects", headers=admin, json={"name": "Nuevo"}).status_code == 201
    r = client.post("/api/users", headers=admin, json={
        "email": "nuevo@x.com", "name": "Nuevo", "password": PW, "role": "member"})
    assert r.status_code == 201
    assert client.patch(f"/api/users/{r.json()['id']}", headers=admin, json={"is_active": False}).status_code == 200


def test_alfredo_registra_horas_a_nombre_de_otros(client, admin, hector):
    ids = _ids(client, admin)
    r = client.post("/api/entries", headers=admin, json={
        "project_id": 1, "work_date": _monday().isoformat(), "hours": "3", "user_id": ids["Héctor"]})
    assert r.status_code == 201 and r.json()["user_id"] == ids["Héctor"] and r.json()["status"] == "approved"
