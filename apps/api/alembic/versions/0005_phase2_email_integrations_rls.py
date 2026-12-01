"""email outbox, integrations, idempotent tasks, row-level security

Revision ID: 0005_phase2
Revises: 0004_billing
Create Date: 2026-12-01 10:00:00
"""

import sqlalchemy as sa

from alembic import op

revision = "0005_phase2"
down_revision = "0004_billing"
branch_labels = None
depends_on = None

# Every table that carries workspace_id. Keep in sync with models (tests/test_rls.py checks this).
TENANT_TABLES = [
    "workspace_members",
    "tenant_settings",
    "conversations",
    "messages",
    "usage_events",
    "credit_ledger",
    "knowledge_bases",
    "files",
    "document_chunks",
    "tasks",
    "task_steps",
    "approvals",
    "research_sources",
    "feedback",
    "assets",
    "subscriptions",
    "payments",
    "invites",
    "integrations",
]
NULLABLE_TENANT_TABLES = ["audit_logs", "email_outbox"]  # NULL workspace = platform-level row

_UNBOUND = "coalesce(current_setting('app.workspace_id', true), '') = ''"
_SAME_WS = "workspace_id::text = current_setting('app.workspace_id', true)"


def upgrade() -> None:
    op.create_table(
        "email_outbox",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=True),
        sa.Column("to_address", sa.String(length=320), nullable=False),
        sa.Column("subject", sa.String(length=300), nullable=False),
        sa.Column("body_text", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("backend", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("provider_message_id", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_email_created", "email_outbox", ["created_at"], unique=False)
    op.create_table(
        "integrations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("account_label", sa.String(length=200), nullable=True),
        sa.Column("scopes", sa.String(length=500), nullable=False),
        sa.Column("token_encrypted", sa.Text(), nullable=False),
        sa.Column("connected_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["connected_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_integration_ws_provider", "integrations", ["workspace_id", "provider"], unique=True)
    op.add_column("tasks", sa.Column("idempotency_key", sa.String(length=80), nullable=True))
    op.create_index("uq_tasks_idem", "tasks", ["workspace_id", "idempotency_key"], unique=True)

    if op.get_bind().dialect.name != "postgresql":
        return
    for t in TENANT_TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {t} USING ({_UNBOUND} OR {_SAME_WS})")
    for t in NULLABLE_TENANT_TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {t} USING ({_UNBOUND} OR {_SAME_WS}) "
            f"WITH CHECK ({_UNBOUND} OR workspace_id IS NULL OR {_SAME_WS})"
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        for t in TENANT_TABLES + NULLABLE_TENANT_TABLES:
            if t in ("integrations", "email_outbox"):
                continue
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {t}")
            op.execute(f"ALTER TABLE {t} NO FORCE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {t} DISABLE ROW LEVEL SECURITY")
    op.drop_index("uq_tasks_idem", table_name="tasks")
    op.drop_column("tasks", "idempotency_key")
    op.drop_index("uq_integration_ws_provider", table_name="integrations")
    op.drop_table("integrations")
    op.drop_index("ix_email_created", table_name="email_outbox")
    op.drop_table("email_outbox")
