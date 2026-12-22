"""Миграция 0015: аналитика, квоты ИИ, телеметрия /chat, runtime-настройки и аудит."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0015_admin_analytics_quotas_ops"
down_revision: str | None = "0014_notifications_shares_feedback"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Добавляет таблицы и поля для админ-аналитики, квот UTC+5, аудита и ops."""
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(sa.Column("last_active_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("daily_ai_limit_override", sa.Integer(), nullable=True))
        batch_op.create_index("ix_users_last_active_at", ["last_active_at"])

    with op.batch_alter_table("announcements") as batch_op:
        batch_op.add_column(
            sa.Column("is_banner", sa.Boolean(), server_default="0", nullable=False)
        )
        batch_op.add_column(sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))

    with op.batch_alter_table("moderation_events") as batch_op:
        batch_op.add_column(
            sa.Column(
                "target_type",
                sa.String(length=32),
                server_default="user",
                nullable=False,
            )
        )
        batch_op.alter_column(
            "target_id",
            existing_type=sa.String(length=36),
            type_=sa.String(length=64),
            nullable=True,
        )
        batch_op.alter_column(
            "action",
            existing_type=sa.String(length=16),
            type_=sa.String(length=48),
            nullable=False,
        )
        batch_op.add_column(sa.Column("details_json", sa.JSON(), nullable=True))
        batch_op.create_index("ix_moderation_events_created_at", ["created_at"])

    op.create_table(
        "user_daily_activity",
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("day_utc5", sa.String(length=10), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "day_utc5"),
    )
    op.create_index(
        "ix_user_daily_activity_day_user",
        "user_daily_activity",
        ["day_utc5", "user_id"],
    )

    op.create_table(
        "chat_llm_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("thread_id", sa.String(length=36), nullable=True),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("model_id", sa.String(length=128), nullable=False),
        sa.Column("is_byok", sa.Boolean(), server_default="0", nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("model_requests_cnt", sa.Integer(), server_default="0", nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("total_duration_ms", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["thread_id"], ["chat_threads.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_chat_llm_runs_user_id", "chat_llm_runs", ["user_id"])
    op.create_index("ix_chat_llm_runs_thread_id", "chat_llm_runs", ["thread_id"])
    op.create_index(
        "ix_chat_llm_runs_budget_global",
        "chat_llm_runs",
        ["created_at", "status", "model_requests_cnt"],
    )
    op.create_index(
        "ix_chat_llm_runs_budget_user",
        "chat_llm_runs",
        ["user_id", "created_at", "status", "model_requests_cnt"],
    )

    op.create_table(
        "app_runtime_settings",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("value_json", sa.JSON(), nullable=False),
        sa.Column("updated_by", sa.String(length=36), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("key"),
    )


def downgrade() -> None:
    """Откатывает таблицы и поля админ-аналитики, квот и ops."""
    op.drop_table("app_runtime_settings")

    op.drop_index("ix_chat_llm_runs_budget_user", table_name="chat_llm_runs")
    op.drop_index("ix_chat_llm_runs_budget_global", table_name="chat_llm_runs")
    op.drop_index("ix_chat_llm_runs_thread_id", table_name="chat_llm_runs")
    op.drop_index("ix_chat_llm_runs_user_id", table_name="chat_llm_runs")
    op.drop_table("chat_llm_runs")

    op.drop_index("ix_user_daily_activity_day_user", table_name="user_daily_activity")
    op.drop_table("user_daily_activity")

    op.execute(sa.text("UPDATE moderation_events SET target_id = '' WHERE target_id IS NULL"))
    op.execute(sa.text("UPDATE moderation_events SET action = SUBSTR(action, 1, 16)"))
    with op.batch_alter_table("moderation_events") as batch_op:
        batch_op.drop_index("ix_moderation_events_created_at")
        batch_op.drop_column("details_json")
        batch_op.alter_column(
            "action",
            existing_type=sa.String(length=48),
            type_=sa.String(length=16),
            nullable=False,
        )
        batch_op.alter_column(
            "target_id",
            existing_type=sa.String(length=64),
            type_=sa.String(length=36),
            nullable=False,
        )
        batch_op.drop_column("target_type")

    with op.batch_alter_table("announcements") as batch_op:
        batch_op.drop_column("updated_at")
        batch_op.drop_column("is_banner")

    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_index("ix_users_last_active_at")
        batch_op.drop_column("daily_ai_limit_override")
        batch_op.drop_column("last_active_at")
