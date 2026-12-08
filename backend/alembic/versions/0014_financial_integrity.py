"""Extend financial approvals to cash sessions and ledger entries."""

import sqlalchemy as sa

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def preserve_adjustments():
    op.execute(
        "CREATE TEMP TABLE saved_receivable_adjustments AS SELECT * FROM receivable_adjustments"
    )
    op.drop_table("receivable_adjustments")


def restore_adjustments():
    op.create_table(
        "receivable_adjustments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sale_id", sa.String(36), sa.ForeignKey("sales.id"), nullable=False),
        sa.Column(
            "approval_id",
            sa.String(36),
            sa.ForeignKey("financial_approvals.id"),
            unique=True,
            nullable=False,
        ),
        sa.Column("amount_minor", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
    )
    op.create_index("ix_receivable_adjustments_sale_id", "receivable_adjustments", ["sale_id"])
    op.execute(
        "INSERT INTO receivable_adjustments (id, created_at, sale_id, approval_id, amount_minor, reason) "
        "SELECT id, created_at, sale_id, approval_id, amount_minor, reason FROM saved_receivable_adjustments"
    )
    op.execute("DROP TABLE saved_receivable_adjustments")


def upgrade():
    preserve_adjustments()
    with op.batch_alter_table("financial_approvals", recreate="always") as batch:
        batch.alter_column("sale_id", existing_type=sa.String(36), nullable=True)
        batch.add_column(sa.Column("cash_session_id", sa.String(36)))
        batch.add_column(sa.Column("finance_entry_id", sa.String(36)))
        batch.create_foreign_key(
            "fk_financial_approvals_cash_session_id_cash_sessions",
            "cash_sessions",
            ["cash_session_id"],
            ["id"],
        )
        batch.create_foreign_key(
            "fk_financial_approvals_finance_entry_id_sale_finance_entries",
            "sale_finance_entries",
            ["finance_entry_id"],
            ["id"],
        )
        batch.create_check_constraint(
            "single_target",
            "(sale_id IS NOT NULL) + (cash_session_id IS NOT NULL) + (finance_entry_id IS NOT NULL) = 1",
        )
    restore_adjustments()
    op.add_column("cash_sessions", sa.Column("closing_review", sa.JSON()))


def downgrade():
    preserve_adjustments()
    op.execute("DELETE FROM financial_approvals WHERE sale_id IS NULL")
    with op.batch_alter_table("financial_approvals", recreate="always") as batch:
        batch.drop_constraint(op.f("ck_financial_approvals_single_target"), type_="check")
        batch.drop_constraint(
            "fk_financial_approvals_cash_session_id_cash_sessions", type_="foreignkey"
        )
        batch.drop_constraint(
            "fk_financial_approvals_finance_entry_id_sale_finance_entries", type_="foreignkey"
        )
        batch.drop_column("cash_session_id")
        batch.drop_column("finance_entry_id")
        batch.alter_column("sale_id", existing_type=sa.String(36), nullable=False)
    restore_adjustments()
    op.drop_column("cash_sessions", "closing_review")
