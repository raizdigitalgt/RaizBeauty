"""Distingue las revocaciones y el estado de entrega de las invitaciones."""

import sqlalchemy as sa

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("user_invitations", sa.Column("revoked_at", sa.DateTime(timezone=True)))
    op.add_column(
        "user_invitations",
        sa.Column("delivery_status", sa.String(20), nullable=False, server_default="UNKNOWN"),
    )
    # Legacy used_at meant acceptance or cancellation. Match each acceptance to the
    # most recent token closed before its audit event for the same membership.
    op.execute("""
        UPDATE user_invitations AS invitation
        SET revoked_at = used_at, used_at = NULL
        WHERE used_at IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM audit_logs AS event
            WHERE event.action = 'auth.accept_invitation'
              AND event.tenant_id = invitation.tenant_id
              AND event.record_id = invitation.membership_id
              AND event.created_at >= invitation.used_at
              AND NOT EXISTS (
                  SELECT 1 FROM user_invitations AS newer
                  WHERE newer.tenant_id = invitation.tenant_id
                    AND newer.membership_id = invitation.membership_id
                    AND newer.used_at > invitation.used_at
                    AND newer.used_at <= event.created_at
              )
        )
    """)
    op.create_index(
        "ix_invitation_tenant_member_created",
        "user_invitations",
        ["tenant_id", "membership_id", "created_at"],
    )


def downgrade():
    op.execute("UPDATE user_invitations SET used_at = revoked_at WHERE revoked_at IS NOT NULL")
    op.drop_index("ix_invitation_tenant_member_created", table_name="user_invitations")
    op.drop_column("user_invitations", "delivery_status")
    op.drop_column("user_invitations", "revoked_at")
