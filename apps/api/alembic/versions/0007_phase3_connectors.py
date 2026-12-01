"""document connector sources

Revision ID: 0007_connectors
Revises: 0006_phase3
Create Date: 2026-12-01 20:00:00
"""

import sqlalchemy as sa

from alembic import op

revision = "0007_connectors"
down_revision = "0006_phase3"
branch_labels = None
depends_on = None

TENANT_TABLES = ["connector_sources"]
_POLICY = (
    "coalesce(current_setting('app.workspace_id', true), '') = '' "
    "OR workspace_id::text = current_setting('app.workspace_id', true)"
)


def upgrade() -> None:
    op.create_table(
        "connector_sources",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("external_id", sa.String(length=300), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("knowledge_base_id", sa.Uuid(), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("error", sa.String(length=300), nullable=True),
        sa.Column("remote_modified", sa.String(length=40), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["file_id"], ["files.id"]),
        sa.ForeignKeyConstraint(["knowledge_base_id"], ["knowledge_bases.id"]),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_connector_ws", "connector_sources", ["workspace_id", "created_at"], unique=False)
    op.create_index("uq_connector_src", "connector_sources", ["workspace_id", "provider", "external_id"], unique=True)
    if op.get_bind().dialect.name == "postgresql":
        for t in TENANT_TABLES:
            op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
            op.execute(f"CREATE POLICY tenant_isolation ON {t} USING ({_POLICY})")


def downgrade() -> None:
    op.drop_index("uq_connector_src", table_name="connector_sources")
    op.drop_index("ix_connector_ws", table_name="connector_sources")
    op.drop_table("connector_sources")
