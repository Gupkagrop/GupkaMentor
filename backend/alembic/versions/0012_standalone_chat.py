"""Миграция 0012: таблицы личного свободного ИИ-чата (chat_threads, chat_messages)."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0012_standalone_chat"
down_revision: str | None = "0011_fts5_and_project_memory"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Создаёт таблицы chat_threads и chat_messages с индексами и ограничением идемпотентности."""
    op.create_table(
        "chat_threads",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("linked_project_id", sa.String(length=36), nullable=True),
        sa.Column("system_prompt", sa.Text(), nullable=False),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["linked_project_id"], ["projects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_chat_threads_user_id",
        "chat_threads",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "ix_chat_threads_linked_project_id",
        "chat_threads",
        ["linked_project_id"],
        unique=False,
    )
    op.create_index(
        "ix_chat_threads_user_activity",
        "chat_threads",
        ["user_id", "last_activity_at", "id"],
        unique=False,
    )

    op.create_table(
        "chat_messages",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("thread_id", sa.String(length=36), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("attachments_meta_json", sa.JSON(), nullable=False),
        sa.Column("model_id", sa.String(length=120), nullable=True),
        sa.Column("client_message_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["thread_id"], ["chat_threads.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "thread_id",
            "client_message_id",
            name="uq_chat_messages_thread_client_message_id",
        ),
    )
    op.create_index(
        "ix_chat_messages_thread_id",
        "chat_messages",
        ["thread_id"],
        unique=False,
    )
    op.create_index(
        "ix_chat_messages_thread_created",
        "chat_messages",
        ["thread_id", "created_at", "id"],
        unique=False,
    )


def downgrade() -> None:
    """Удаляет таблицы chat_messages и chat_threads вместе с их индексами."""
    op.drop_index("ix_chat_messages_thread_created", table_name="chat_messages")
    op.drop_index("ix_chat_messages_thread_id", table_name="chat_messages")
    op.drop_table("chat_messages")
    op.drop_index("ix_chat_threads_user_activity", table_name="chat_threads")
    op.drop_index("ix_chat_threads_linked_project_id", table_name="chat_threads")
    op.drop_index("ix_chat_threads_user_id", table_name="chat_threads")
    op.drop_table("chat_threads")
