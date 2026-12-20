"""git repo and commit on time entries

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-13 12:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Nullable: existing entries have no commit, and not all work produces one.
    op.add_column("time_entries", sa.Column("repo", sa.String(200), nullable=True))
    op.add_column("time_entries", sa.Column("commit_sha", sa.String(40), nullable=True))


def downgrade() -> None:
    op.drop_column("time_entries", "commit_sha")
    op.drop_column("time_entries", "repo")
