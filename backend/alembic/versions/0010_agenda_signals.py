"""Persisted agenda invalidations."""

import sqlalchemy as sa

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "agenda_signals",
        sa.Column("sequence", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("branch_id", sa.String(36), sa.ForeignKey("branches.id")),
        sa.Column("kind", sa.String(48), nullable=False),
        sqlite_autoincrement=True,
    )
    op.create_index(
        "ix_agenda_signals_tenant_sequence", "agenda_signals", ["tenant_id", "sequence"]
    )


def downgrade():
    op.drop_table("agenda_signals")
