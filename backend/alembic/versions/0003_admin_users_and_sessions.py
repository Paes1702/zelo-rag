"""add admin_users, admin_sessions, and tenants.bot_scope

Revision ID: 0003
Revises: 0002
Create Date: 2026-08-15

Additive migration only — admin_key columns are removed separately in 0004,
once the new login-based auth path is fully wired up and every caller has
switched over. Splitting it this way means the app never has a broken
in-between state where admin_key is gone but nothing replaces it yet.
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("bot_scope", sa.String(), nullable=False, server_default=""))

    op.create_table(
        "admin_users",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("email", sa.String, nullable=False),
        sa.Column("password_hash", sa.String, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_admin_users_tenant_id", "admin_users", ["tenant_id"])
    op.create_index("ix_admin_users_email", "admin_users", ["email"], unique=True)

    op.create_table(
        "admin_sessions",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("admin_user_id", sa.Uuid, sa.ForeignKey("admin_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("session_lookup", sa.String, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_admin_sessions_admin_user_id", "admin_sessions", ["admin_user_id"])
    op.create_index("ix_admin_sessions_session_lookup", "admin_sessions", ["session_lookup"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_admin_sessions_session_lookup", table_name="admin_sessions")
    op.drop_index("ix_admin_sessions_admin_user_id", table_name="admin_sessions")
    op.drop_table("admin_sessions")
    op.drop_index("ix_admin_users_email", table_name="admin_users")
    op.drop_index("ix_admin_users_tenant_id", table_name="admin_users")
    op.drop_table("admin_users")
    op.drop_column("tenants", "bot_scope")
