"""Корзина удалённых задач бэклога."""

import sqlalchemy as sa

from alembic import op

revision = "0020_backlog_trash"
down_revision = "0019_discussion_threads"


def upgrade() -> None:
    op.add_column("backlog_items", sa.Column("due_date", sa.String(10)))
    op.create_table(
        "backlog_trash",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_backlog_trash_project_id", "backlog_trash", ["project_id"])


def downgrade() -> None:
    op.drop_column("backlog_items", "due_date")
    op.drop_index("ix_backlog_trash_project_id", table_name="backlog_trash")
    op.drop_table("backlog_trash")
