from fastapi import APIRouter, Depends

from .. import github
from ..deps import require_roles
from ..models import User

router = APIRouter(prefix="/api/github", tags=["github"])
can_log = require_roles("superadmin", "member")


@router.get("/repos")
def repos(user: User = Depends(can_log)):
    return {"enabled": github.enabled(), "repos": github.list_repos()}


@router.get("/commits")
def commits(repo: str, user: User = Depends(can_log)):
    return github.recent_commits(repo) if github.verifies() else []
