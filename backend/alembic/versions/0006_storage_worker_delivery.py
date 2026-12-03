"""Categorías de archivos, logotipos y estado de operaciones."""

import sqlalchemy as sa

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "private_files",
        sa.Column("category", sa.String(20), nullable=False, server_default="documents"),
    )
    op.execute(
        "UPDATE private_files SET category='payments' WHERE id IN (SELECT attachment_id FROM payments)"
    )
    op.execute(
        "UPDATE private_files SET category='support' WHERE category='documents' AND id IN (SELECT attachment_id FROM support_ticket_messages)"
    )
    op.add_column("tenant_settings", sa.Column("logo_file_id", sa.String(36)))
    op.add_column(
        "tenant_settings",
        sa.Column("commercial_email", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column("email_delivery_logs", sa.Column("error_code", sa.String(32)))
    op.add_column("scheduled_jobs", sa.Column("last_success_at", sa.DateTime(timezone=True)))
    op.add_column("scheduled_jobs", sa.Column("last_outcome", sa.String(16)))


def downgrade():
    op.drop_column("scheduled_jobs", "last_outcome")
    op.drop_column("scheduled_jobs", "last_success_at")
    op.drop_column("email_delivery_logs", "error_code")
    op.drop_column("tenant_settings", "commercial_email")
    op.drop_column("tenant_settings", "logo_file_id")
    op.drop_column("private_files", "category")
