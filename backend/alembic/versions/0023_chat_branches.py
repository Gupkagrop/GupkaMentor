"""Связи ответвлений личных диалогов."""

import sqlalchemy as sa

from alembic import op

revision = "0023_chat_branches"
down_revision = "0022_mentor_decisions"


def upgrade() -> None:
    op.create_table(
        "chat_branches",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "source_thread_id",
            sa.String(36),
            sa.ForeignKey("chat_threads.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "source_message_id",
            sa.String(36),
            sa.ForeignKey("chat_messages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "branch_thread_id",
            sa.String(36),
            sa.ForeignKey("chat_threads.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_chat_branches_source_thread_id", "chat_branches", ["source_thread_id"])
    op.create_index("ix_chat_branches_source_message_id", "chat_branches", ["source_message_id"])


def downgrade() -> None:
    op.drop_index("ix_chat_branches_source_message_id", table_name="chat_branches")
    op.drop_index("ix_chat_branches_source_thread_id", table_name="chat_branches")
    op.drop_table("chat_branches")
