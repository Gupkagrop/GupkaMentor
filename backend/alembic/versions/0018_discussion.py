"""Обсуждения проекта и задержка до первого фрагмента."""

import sqlalchemy as sa

from alembic import op

revision = "0018_discussion"
down_revision = "0017_registration_invitations"


def upgrade() -> None:
    op.create_table(
        "discussion_notes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "author_id",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("mention", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("target", sa.String(64), nullable=False),
        sa.Column("text", sa.String(1200), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_notes_feed", "discussion_notes", ["project_id", "created_at"])
    op.add_column("chat_llm_runs", sa.Column("first_delta_ms", sa.Integer()))


def downgrade() -> None:
    op.drop_column("chat_llm_runs", "first_delta_ms")
    op.drop_table("discussion_notes")
