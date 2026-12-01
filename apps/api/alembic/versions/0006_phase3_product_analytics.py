"""product analytics events and in-app feedback

Revision ID: 0006_phase3
Revises: 0005_phase2
Create Date: 2026-12-01 19:00:00
"""

import sqlalchemy as sa

from alembic import op

revision = "0006_phase3"
down_revision = "0005_phase2"
branch_labels = None
depends_on = None

TENANT_TABLES = ["product_events", "product_feedback"]
_POLICY = (
    "coalesce(current_setting('app.workspace_id', true), '') = '' "
    "OR workspace_id::text = current_setting('app.workspace_id', true)"
)


def upgrade() -> None:
    op.create_table(
        "product_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("properties", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_pe_name_created", "product_events", ["name", "created_at"], unique=False)
    op.create_index("ix_pe_user_created", "product_events", ["user_id", "created_at"], unique=False)
    op.create_index("ix_pe_ws_created", "product_events", ["workspace_id", "created_at"], unique=False)
    op.create_table(
        "product_feedback",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("page", sa.String(length=200), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_pf_created", "product_feedback", ["created_at"], unique=False)
    if op.get_bind().dialect.name == "postgresql":
        for t in TENANT_TABLES:
            op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
            op.execute(f"CREATE POLICY tenant_isolation ON {t} USING ({_POLICY})")


def downgrade() -> None:
    op.drop_index("ix_pf_created", table_name="product_feedback")
    op.drop_table("product_feedback")
    op.drop_index("ix_pe_ws_created", table_name="product_events")
    op.drop_index("ix_pe_user_created", table_name="product_events")
    op.drop_index("ix_pe_name_created", table_name="product_events")
    op.drop_table("product_events")
