"""Activación de plataforma y retención de respaldos."""

import sqlalchemy as sa

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("backup_records", sa.Column("deleted_at", sa.DateTime(timezone=True)))
    op.create_table(
        "platform_activation_tokens",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_platform_activation_tokens_user_id_users"
        ),
        sa.UniqueConstraint("digest", name="uq_platform_activation_tokens_digest"),
    )
    op.create_index(
        "ix_platform_activation_tokens_user_id", "platform_activation_tokens", ["user_id"]
    )


def downgrade():
    op.drop_index("ix_platform_activation_tokens_user_id", table_name="platform_activation_tokens")
    op.drop_table("platform_activation_tokens")
    op.drop_column("backup_records", "deleted_at")
