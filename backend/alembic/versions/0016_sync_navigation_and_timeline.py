"""Миграция 0016: синхронизация навигации, фактические даты спринтов и project_events."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0016_sync_navigation_and_timeline"
down_revision: str | None = "0015_admin_analytics_quotas_ops"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Добавляет поля синхронизации навигации, даты спринтов и таблицу project_events."""
    with op.batch_alter_table("user_preferences") as batch_op:
        batch_op.add_column(
            sa.Column("navigation_json", sa.JSON(), server_default="{}", nullable=False)
        )
        batch_op.add_column(
            sa.Column("navigation_revision", sa.Integer(), server_default="0", nullable=False)
        )

    with op.batch_alter_table("sprints") as batch_op:
        batch_op.add_column(sa.Column("started_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        "project_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("event_type", sa.String(length=48), nullable=False),
        sa.Column("actor_user_id", sa.String(length=36), nullable=True),
        sa.Column("entity_type", sa.String(length=32), nullable=True),
        sa.Column("entity_id", sa.String(length=64), nullable=True),
        sa.Column("meta_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_project_events_project_id", "project_events", ["project_id"])
    op.create_index("ix_project_events_actor_user_id", "project_events", ["actor_user_id"])
    op.create_index(
        "ix_project_events_project_created_id",
        "project_events",
        ["project_id", "created_at", "id"],
    )


def downgrade() -> None:
    """Откатывает таблицу project_events и поля миграции 0016."""
    op.drop_index("ix_project_events_project_created_id", table_name="project_events")
    op.drop_index("ix_project_events_actor_user_id", table_name="project_events")
    op.drop_index("ix_project_events_project_id", table_name="project_events")
    op.drop_table("project_events")

    with op.batch_alter_table("sprints") as batch_op:
        batch_op.drop_column("completed_at")
        batch_op.drop_column("started_at")

    with op.batch_alter_table("user_preferences") as batch_op:
        batch_op.drop_column("navigation_revision")
        batch_op.drop_column("navigation_json")
