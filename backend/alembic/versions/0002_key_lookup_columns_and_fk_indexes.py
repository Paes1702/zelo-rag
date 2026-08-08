"""add indexed API-key lookup columns and foreign-key indexes

Revision ID: 0002
Revises: 0001
Create Date: 2026-08-07

Authentication used to load every tenant and argon2-verify against each one
until a match was found — O(N tenants) of deliberately-slow, event-loop-blocking
CPU per request. These two columns hold a SHA-256 digest of the raw key so
lookup is a single indexed row fetch.

Also indexes the three foreign-key columns that were left unindexed by 0001;
`messages.conversation_id` in particular is joined by the metrics query over a
table that grows two rows per chat turn.
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # server_default="" is required because SQLite cannot ADD a NOT NULL column
    # without one. It is inert in practice: every write path populates the value
    # explicitly (see app.models.tenant.build_tenant), and there is no
    # pre-existing data to backfill (pre-launch).
    op.add_column("tenants", sa.Column("public_key_lookup", sa.String(), nullable=False, server_default=""))
    op.add_column("tenants", sa.Column("admin_key_lookup", sa.String(), nullable=False, server_default=""))
    op.create_index("ix_tenants_public_key_lookup", "tenants", ["public_key_lookup"], unique=True)
    op.create_index("ix_tenants_admin_key_lookup", "tenants", ["admin_key_lookup"], unique=True)

    op.create_index("ix_documents_tenant_id", "documents", ["tenant_id"])
    op.create_index("ix_conversations_tenant_id", "conversations", ["tenant_id"])
    op.create_index("ix_messages_conversation_id", "messages", ["conversation_id"])


def downgrade() -> None:
    op.drop_index("ix_messages_conversation_id", table_name="messages")
    op.drop_index("ix_conversations_tenant_id", table_name="conversations")
    op.drop_index("ix_documents_tenant_id", table_name="documents")
    op.drop_index("ix_tenants_admin_key_lookup", table_name="tenants")
    op.drop_index("ix_tenants_public_key_lookup", table_name="tenants")
    op.drop_column("tenants", "admin_key_lookup")
    op.drop_column("tenants", "public_key_lookup")
