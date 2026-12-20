from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user, superadmin_only
from ..models import Project, User
from ..schemas import ProjectCreate, ProjectOut, ProjectUpdate

router = APIRouter(prefix="/api/projects", tags=["projects"])


def _name_taken(db: Session, name: str, exclude_id: int | None = None) -> bool:
    q = select(Project.id).where(func.lower(Project.name) == name.lower())
    if exclude_id is not None:
        q = q.where(Project.id != exclude_id)
    return db.scalar(q) is not None


@router.get("", response_model=list[ProjectOut])
def list_projects(
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    _: User = Depends(current_user),
):
    q = select(Project).order_by(Project.name)
    if not include_inactive:
        q = q.where(Project.is_active.is_(True))
    return db.scalars(q).all()


@router.post("", response_model=ProjectOut, status_code=201)
def create_project(body: ProjectCreate, db: Session = Depends(get_db), _: User = Depends(superadmin_only)):
    name = body.name.strip()
    if _name_taken(db, name):
        raise HTTPException(409, "Ya existe un proyecto con ese nombre")
    project = Project(name=name)
    db.add(project)
    db.commit()
    return project


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: int,
    body: ProjectUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(superadmin_only),
):
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Proyecto no encontrado")
    data = body.model_dump(exclude_unset=True)
    if "name" in data:
        data["name"] = data["name"].strip()
        if _name_taken(db, data["name"], exclude_id=project.id):
            raise HTTPException(409, "Ya existe un proyecto con ese nombre")
    for field, value in data.items():
        setattr(project, field, value)
    db.commit()
    return project
