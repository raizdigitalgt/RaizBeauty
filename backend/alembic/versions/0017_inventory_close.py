"""Index confirmed inventory movements by branch and recording instant."""

from alembic import op

revision = "0017_inventory_close"
down_revision = "0016_inventory"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        "ix_inventory_movements_history",
        "inventory_movements",
        ["tenant_id", "branch_id", "created_at", "id"],
    )


def downgrade():
    op.drop_index("ix_inventory_movements_history", table_name="inventory_movements")
