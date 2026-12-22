"""Миграция 0013: жизненный цикл проектов (archived_at и персональный last_opened_at)."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0013_project_lifecycle"
down_revision: str | None = "0012_standalone_chat"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Добавляет archived_at в projects (с индексом) и last_opened_at в project_members."""
    op.add_column(
        "projects",
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_projects_archived_at",
        "projects",
        ["archived_at"],
        unique=False,
    )
    op.add_column(
        "project_members",
        sa.Column("last_opened_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    """Откатывает last_opened_at, индекс и archived_at."""
    op.drop_column("project_members", "last_opened_at")
    op.drop_index("ix_projects_archived_at", table_name="projects")
    op.drop_column("projects", "archived_at")
