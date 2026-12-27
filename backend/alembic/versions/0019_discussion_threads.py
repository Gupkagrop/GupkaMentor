"""Ответы, упоминания и персональное состояние обсуждений."""

import sqlalchemy as sa

from alembic import op

revision = "0019_discussion_threads"
down_revision = "0018_discussion"


def upgrade() -> None:
    with op.batch_alter_table("discussion_notes") as batch:
        batch.add_column(sa.Column("parent_id", sa.String(36), nullable=True))
        batch.add_column(sa.Column("mentions", sa.JSON(), nullable=False, server_default="[]"))
        batch.add_column(sa.Column("updated_at", sa.DateTime(), nullable=True))
        batch.create_foreign_key(
            "fk_discussion_parent", "discussion_notes", ["parent_id"], ["id"], ondelete="SET NULL"
        )
    op.execute(
        "UPDATE discussion_notes SET mentions = json_array(mention) WHERE mention IS NOT NULL"
    )
    op.create_table(
        "discussion_state",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("target", sa.String(64), nullable=False),
        sa.Column("subscribed", sa.Boolean(), nullable=False),
        sa.Column("read_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("project_id", "user_id", "target", name="uq_discussion_state"),
    )
    op.create_table(
        "email_preferences",
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("daily_events", sa.Boolean(), nullable=False),
        sa.Column("weekly_digest", sa.Boolean(), nullable=False),
        sa.Column("daily_sent_at", sa.DateTime(), nullable=True),
        sa.Column("weekly_sent_at", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("email_preferences")
    op.drop_table("discussion_state")
    with op.batch_alter_table("discussion_notes") as batch:
        batch.drop_constraint("fk_discussion_parent", type_="foreignkey")
        batch.drop_column("updated_at")
        batch.drop_column("mentions")
        batch.drop_column("parent_id")
