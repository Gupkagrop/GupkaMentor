"""Добавляет индекс подстрок сообщений с поддержкой кириллицы."""

from alembic import op
from app.storage.message_search import MESSAGE_TABLES, drop_message_search, ensure_message_search

revision = "0024_message_search"
down_revision = "0023_chat_branches"


def upgrade() -> None:
    for table in MESSAGE_TABLES:
        ensure_message_search(op.get_bind(), table)


def downgrade() -> None:
    for table in MESSAGE_TABLES:
        drop_message_search(op.get_bind(), table)
