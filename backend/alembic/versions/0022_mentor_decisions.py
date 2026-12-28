"""Журнал решений в памяти проекта."""

import sqlalchemy as sa

from alembic import op

revision = "0022_mentor_decisions"
down_revision = "0021_team_review"


def upgrade() -> None:
    op.create_table(
        "mentor_excluded_materials",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "material_id",
            sa.String(36),
            sa.ForeignKey("materials.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.UniqueConstraint("project_id", "material_id"),
    )
    op.create_index(
        "ix_mentor_excluded_materials_project_id", "mentor_excluded_materials", ["project_id"]
    )
    op.create_index(
        "ix_mentor_excluded_materials_material_id", "mentor_excluded_materials", ["material_id"]
    )
    op.create_table(
        "mentor_decision_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("memory_id", sa.String(36), nullable=False),
        sa.Column("author_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        "ix_mentor_decision_events_project_id", "mentor_decision_events", ["project_id"]
    )
    op.create_index("ix_mentor_decision_events_memory_id", "mentor_decision_events", ["memory_id"])


def downgrade() -> None:
    op.drop_index("ix_mentor_decision_events_memory_id", table_name="mentor_decision_events")
    op.drop_index("ix_mentor_decision_events_project_id", table_name="mentor_decision_events")
    op.drop_table("mentor_decision_events")
    op.drop_index(
        "ix_mentor_excluded_materials_material_id", table_name="mentor_excluded_materials"
    )
    op.drop_index("ix_mentor_excluded_materials_project_id", table_name="mentor_excluded_materials")
    op.drop_table("mentor_excluded_materials")
