import pytest

from app import github
from app.config import get_settings

SHA = "a1b2c3d" + "0" * 33
REPO = "cmorenoTFA/SAGE-API"


@pytest.fixture()
def gh(monkeypatch):
    monkeypatch.setattr(get_settings(), "GITHUB_TOKEN", "t")

    def fake(path):
        if path.startswith("/user/repos"):
            return [{"full_name": REPO, "owner": {"login": "cmorenoTFA"}},
                    {"full_name": "alsatech/resta", "owner": {"login": "alsatech"}}]
        return {"sha": SHA} if path == f"/repos/{REPO}/commits/a1b2c3d" else None

    monkeypatch.setattr(github, "_get", fake)


def entry(**extra):
    return {"project_id": 1, "work_date": "2026-01-05", "hours": "2", **extra}


def test_only_owner_repos_listed(client, hector, carlos, gh):
    assert client.get("/api/github/repos", headers=hector).json() == {"enabled": True, "repos": [REPO]}
    assert client.get("/api/github/repos", headers=carlos).status_code == 403


def test_member_must_send_a_real_commit(client, hector, gh):
    for bad in ({}, {"repo": REPO}, {"repo": REPO, "commit": "fffffff"}, {"repo": REPO, "commit": "main"},
                {"repo": "alsatech/resta", "commit": "a1b2c3d"}):
        assert client.post("/api/entries", json=entry(**bad), headers=hector).status_code == 422, bad
    url = f"https://github.com/{REPO}/commit/a1b2c3d"
    r = client.post("/api/entries", json=entry(repo=REPO, commit=url), headers=hector)
    assert r.status_code == 201, r.text
    assert (r.json()["repo"], r.json()["commit_sha"]) == (REPO, SHA)
    # Editing other fields keeps the commit.
    r = client.patch(f"/api/entries/{r.json()['id']}", json={"hours": "3"}, headers=hector)
    assert r.status_code == 200 and r.json()["commit_sha"] == SHA


def test_range_and_admin(client, admin, hector, gh):
    body = {"project_id": 1, "start": "2026-01-05", "end": "2026-01-06", "total_hours": "4"}
    assert client.post("/api/entries/batch", json=body, headers=hector).status_code == 422
    r = client.post("/api/entries/batch", json={**body, "repo": REPO, "commit": "a1b2c3d"}, headers=hector)
    assert [e["commit_sha"] for e in r.json()] == [SHA, SHA]
    assert client.post("/api/entries", json=entry(), headers=admin).status_code == 201


def test_manual_repo_list_without_token(client, hector, monkeypatch):
    monkeypatch.setattr(get_settings(), "GITHUB_REPOS", f"https://github.com/{REPO}.git")
    assert client.get("/api/github/repos", headers=hector).json() == {"enabled": True, "repos": [REPO]}
    assert client.get("/api/github/commits", params={"repo": REPO}, headers=hector).json() == []
    for bad in ({}, {"repo": REPO, "commit": "main"}, {"repo": "x/y", "commit": "a1b2c3d"}):
        assert client.post("/api/entries", json=entry(**bad), headers=hector).status_code == 422, bad
    r = client.post("/api/entries", json=entry(repo=REPO, commit="A1B2C3D"), headers=hector)
    assert r.status_code == 201 and r.json()["commit_sha"] == "a1b2c3d"
