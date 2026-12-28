"""Согласование сохранённых версий документов."""

import sqlalchemy as sa

from alembic import op

revision = "0021_team_review"
down_revision = "0020_backlog_trash"


def upgrade() -> None:
    op.create_table(
        "document_approvals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("module_type", sa.String(50), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column(
            "requested_by",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "reviewer_id",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("project_id", "module_type", name="uq_approval_project_module"),
    )
    op.create_index("ix_document_approvals_project_id", "document_approvals", ["project_id"])

    op.create_table(
        "document_approval_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("module_type", sa.String(50), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(20), nullable=False),
        sa.Column("actor_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("reviewer_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("excerpt", sa.Text(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        "ix_document_approval_events_project_id", "document_approval_events", ["project_id"]
    )

    op.create_table(
        "section_owners",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("module_type", sa.String(50), nullable=False),
        sa.Column(
            "user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.UniqueConstraint("project_id", "module_type", name="uq_section_owner_project_module"),
    )
    op.create_index("ix_section_owners_project_id", "section_owners", ["project_id"])

    op.create_table(
        "personal_project_shares",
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
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("sections_json", sa.JSON(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("project_id", "user_id", name="uq_personal_share_project_user"),
    )
    op.create_index(
        "ix_personal_project_shares_project_id", "personal_project_shares", ["project_id"]
    )
    op.create_index("ix_personal_project_shares_user_id", "personal_project_shares", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_personal_project_shares_user_id", table_name="personal_project_shares")
    op.drop_index("ix_personal_project_shares_project_id", table_name="personal_project_shares")
    op.drop_table("personal_project_shares")
    op.drop_index("ix_section_owners_project_id", table_name="section_owners")
    op.drop_table("section_owners")
    op.drop_index("ix_document_approval_events_project_id", table_name="document_approval_events")
    op.drop_table("document_approval_events")
    op.drop_index("ix_document_approvals_project_id", table_name="document_approvals")
    op.drop_table("document_approvals")
