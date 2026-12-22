"""Миграция 0011: долговременная память проекта (project_memory) и FTS5-индекс материалов."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.storage.fts import drop_materials_fts_schema, ensure_materials_fts_schema

revision: str = "0011_fts5_and_project_memory"
down_revision: str | None = "0010_backlog_result_and_cycle_time"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Создаёт таблицу project_memory, индекс и standalone FTS5-индекс материалов."""
    op.create_table(
        "project_memory",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("source_mode", sa.String(length=50), nullable=True),
        sa.Column("source_message_id", sa.String(length=36), nullable=True),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_message_id"], ["messages.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_project_memory_project_id",
        "project_memory",
        ["project_id"],
        unique=False,
    )
    op.create_index(
        "ix_project_memory_project_updated",
        "project_memory",
        ["project_id", "updated_at", "id"],
        unique=False,
    )

    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        ensure_materials_fts_schema(bind, backfill=True)


def downgrade() -> None:
    """Откатывает FTS5-индекс материалов и удаляет таблицу project_memory."""
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        drop_materials_fts_schema(bind)
    op.drop_index("ix_project_memory_project_updated", table_name="project_memory")
    op.drop_index("ix_project_memory_project_id", table_name="project_memory")
    op.drop_table("project_memory")
