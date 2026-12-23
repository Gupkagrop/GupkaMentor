"""Персональные приглашения на регистрацию."""

import sqlalchemy as sa

from alembic import op

revision = "0017_registration_invitations"
down_revision = "0016_sync_navigation_and_timeline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "registration_invitations",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("recipient", sa.String(64), nullable=False, index=True),
        sa.Column(
            "sender_id",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used", sa.Boolean(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("registration_invitations")
