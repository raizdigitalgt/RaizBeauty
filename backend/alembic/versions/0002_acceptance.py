"""Registra el momento de aceptación de una membresía."""

import sqlalchemy as sa

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "tenant_memberships", sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.execute(
        "UPDATE tenant_memberships SET accepted_at = updated_at WHERE active OR "
        "id IN (SELECT record_id FROM audit_logs WHERE action = 'auth.accept_invitation')"
    )


def downgrade():
    op.drop_column("tenant_memberships", "accepted_at")
