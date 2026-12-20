"""Read-only GitHub access: list the client's repos and verify commits."""

import json
import logging
import re
import urllib.error
import urllib.request

from fastapi import HTTPException

from .config import get_settings

log = logging.getLogger("github")
API = "https://api.github.com"
_SHA = re.compile(r"[0-9a-fA-F]{7,40}")


def manual_repos() -> list[str]:
    names = (r.strip().removeprefix("https://github.com/").rstrip("/").removesuffix(".git")
             for r in get_settings().GITHUB_REPOS.split(","))
    return [r for r in names if r.count("/") == 1]


def verifies() -> bool:
    """With a token, repos and commits are checked against GitHub."""
    return bool(get_settings().GITHUB_TOKEN)


def enabled() -> bool:
    return verifies() or bool(manual_repos())


def _get(path: str):
    req = urllib.request.Request(
        API + path,
        headers={
            "Authorization": f"Bearer {get_settings().GITHUB_TOKEN}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "control-horas",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as res:
            return json.load(res)
    except urllib.error.HTTPError as e:
        if e.code in (404, 422):
            return None
        log.warning("github_error status=%s path=%s", e.code, path)
    except (OSError, ValueError) as e:
        log.warning("github_unreachable error=%s path=%s", e, path)
    # 424, not 5xx: the frontend hides 5xx messages behind a generic one.
    raise HTTPException(424, "No se pudo consultar GitHub. Intenta de nuevo")


def list_repos() -> list[str]:
    """Full names of the repos the token can see that belong to the configured owner."""
    if not verifies():
        return manual_repos()
    owner = get_settings().GITHUB_REPO_OWNER.lower()
    names = []
    for page in range(1, 6):
        batch = _get(f"/user/repos?per_page=100&page={page}&sort=pushed") or []
        names += [r["full_name"] for r in batch if r["owner"]["login"].lower() == owner]
        if len(batch) < 100:
            break
    return names


def check_repo(repo: str) -> None:
    # Allowlist: never use the token on a repo outside the dropdown.
    if repo not in list_repos():
        raise HTTPException(422, "Repositorio inválido")


def recent_commits(repo: str) -> list[dict]:
    check_repo(repo)
    return [
        {"sha": c["sha"], "message": c["commit"]["message"].split("\n")[0], "date": c["commit"]["author"]["date"]}
        for c in _get(f"/repos/{repo}/commits?per_page=30") or []
    ]


def resolve_commit(repo: str, value: str) -> str:
    """Accept a short/full hash or a commit URL; return the full hash if it exists in repo."""
    check_repo(repo)
    ref = value.strip().rstrip("/").split("/")[-1]
    # Hex only, so branch names like "main" (or path tricks) are rejected.
    if not verifies():
        # No token: only the format can be checked.
        if not _SHA.fullmatch(ref):
            raise HTTPException(422, "Commit inválido. Pega el hash (7 a 40 caracteres) o la URL del commit")
        return ref.lower()
    commit = _get(f"/repos/{repo}/commits/{ref}") if _SHA.fullmatch(ref) else None
    if commit is None:
        raise HTTPException(422, f"Ese commit no existe en {repo}. Pega el hash o la URL del commit")
    return commit["sha"]
