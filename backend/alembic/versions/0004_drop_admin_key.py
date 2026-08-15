"""drop tenants.admin_key_hash and admin_key_lookup

Revision ID: 0004
Revises: 0003
Create Date: 2026-08-15

admin_key is fully replaced by admin_users + admin_sessions (see 0003) and
every caller has moved to session-based auth in this same change set.
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_index("ix_tenants_admin_key_lookup", table_name="tenants")
    op.drop_column("tenants", "admin_key_lookup")
    op.drop_column("tenants", "admin_key_hash")


def downgrade() -> None:
    op.add_column("tenants", sa.Column("admin_key_hash", sa.String(), nullable=False, server_default=""))
    op.add_column("tenants", sa.Column("admin_key_lookup", sa.String(), nullable=False, server_default=""))
    op.create_index("ix_tenants_admin_key_lookup", "tenants", ["admin_key_lookup"], unique=True)
