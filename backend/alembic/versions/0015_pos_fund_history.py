"""Support multiple applications of one confirmed appointment deposit."""

import sqlalchemy as sa

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("sale_deposit_applications", recreate="always") as batch:
        batch.drop_constraint("uq_sale_deposit_applications_deposit_id", type_="unique")
        batch.create_index("ix_sale_deposit_applications_deposit_id", ["deposit_id"])
    op.create_table(
        "sale_fund_corrections",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sale_id", sa.String(36), sa.ForeignKey("sales.id"), nullable=False),
        sa.Column("target_sale_id", sa.String(36), sa.ForeignKey("sales.id")),
        sa.Column(
            "approval_id",
            sa.String(36),
            sa.ForeignKey("financial_approvals.id"),
            nullable=False,
            unique=True,
        ),
        sa.Column("payment_id", sa.String(36), sa.ForeignKey("sale_payments.id")),
        sa.Column("application_id", sa.String(36), sa.ForeignKey("sale_deposit_applications.id")),
        sa.Column("recognition_id", sa.String(36), sa.ForeignKey("sale_deposit_recognitions.id")),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("amount_minor", sa.Integer(), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
    )
    op.create_index("ix_sale_fund_corrections_sale_id", "sale_fund_corrections", ["sale_id"])


def downgrade():
    duplicate = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT 1 FROM sale_deposit_applications GROUP BY deposit_id HAVING count(*) > 1 LIMIT 1"
            )
        )
        .first()
    )
    if duplicate:
        raise RuntimeError("Revision 0014 cannot represent split deposit applications.")
    if op.get_bind().execute(sa.text("SELECT 1 FROM sale_fund_corrections LIMIT 1")).first():
        raise RuntimeError("Revision 0014 cannot represent fund corrections.")
    op.drop_table("sale_fund_corrections")
    with op.batch_alter_table("sale_deposit_applications", recreate="always") as batch:
        batch.drop_index("ix_sale_deposit_applications_deposit_id")
        batch.create_unique_constraint("uq_sale_deposit_applications_deposit_id", ["deposit_id"])
