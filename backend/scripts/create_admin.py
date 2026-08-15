"""Create the first (or an additional) AdminUser for an EXISTING tenant.

Why this script exists
-----------------------
Migration 0004 drops `tenants.admin_key_hash`/`admin_key_lookup` with no
backfill: it doesn't (and can't, since the old admin_key was itself only a
hash — the platform never had the plaintext to migrate) create an
`admin_users` row for tenants that were created before this app version. On
an existing deployment, running `alembic upgrade head` leaves any tenant
created under the old admin_key flow with *no way to create an admin
account*:

- `POST /platform/tenants` only creates *new* tenants.
- `POST /admin/users` requires an existing session — i.e. an admin who can
  already log in.
- `alembic downgrade 0004` doesn't help either: the old columns come back
  but empty, and there was never a plaintext admin_key to restore.

Run this once per pre-existing tenant, before or after applying migration
0004, to give it its first admin account. Safe to run again afterwards too —
it just adds another admin for that tenant (e.g. to hand a customer their own
login), same as `POST /admin/users` does once someone can already log in.

Usage
-----
    python -m scripts.create_admin --tenant <tenant-id-or-name> \\
        --email admin@example.com --password 'a-strong-password'

Or interactively (omit --password to be prompted, so the password never ends
up in shell history):

    python -m scripts.create_admin --tenant <tenant-id-or-name> \\
        --email admin@example.com
"""

import argparse
import asyncio
import getpass
import sys
import uuid

from app.db import async_session_maker
from app.models.admin_user import AdminUser
from app.repositories.admin_user_repo import AdminUserRepository
from app.repositories.tenant_repo import TenantRepository
from app.security import hash_key

MIN_PASSWORD_LENGTH = 8


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--tenant",
        required=True,
        help="Tenant UUID or exact tenant name (name lookup is used if this doesn't parse as a UUID).",
    )
    parser.add_argument("--email", required=True, help="E-mail for the new admin account.")
    parser.add_argument(
        "--password",
        default=None,
        help="Password for the new admin account. If omitted, you'll be prompted (recommended, "
        "so the password doesn't end up in shell history).",
    )
    return parser.parse_args(argv)


async def _find_tenant(tenant_repo: TenantRepository, tenant_ref: str):
    try:
        tenant_id = uuid.UUID(tenant_ref)
    except ValueError:
        tenant_id = None

    if tenant_id is not None:
        return await tenant_repo.get_by_id(tenant_id)

    # Not a UUID: treat it as a tenant name. There's no dedicated
    # get_by_name lookup (tenant creation is a rare, operator-driven action,
    # so an indexed lookup for it isn't worth the schema churn) — this scans
    # list_all(), which is fine at the target scale (dozens to a few hundred
    # tenants, same assumption documented in the README's Qdrant section).
    matches = [t for t in await tenant_repo.list_all() if t.name == tenant_ref]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        print(
            f"Error: {len(matches)} tenants are named '{tenant_ref}'. Use --tenant <uuid> instead "
            f"to disambiguate (ids: {', '.join(str(t.id) for t in matches)}).",
            file=sys.stderr,
        )
        return None
    return None


async def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)

    email = args.email.strip().lower()
    password = args.password
    if password is None:
        password = getpass.getpass("Password for the new admin: ")

    if len(password) < MIN_PASSWORD_LENGTH:
        print(f"Error: password must be at least {MIN_PASSWORD_LENGTH} characters long.", file=sys.stderr)
        return 1

    async with async_session_maker() as db:
        tenant_repo = TenantRepository(db)
        tenant = await _find_tenant(tenant_repo, args.tenant)
        if tenant is None:
            print(f"Error: no tenant found matching '{args.tenant}'.", file=sys.stderr)
            return 1

        admin_repo = AdminUserRepository(db)
        # admin_email is globally unique across tenants (same rule enforced
        # by POST /platform/tenants and POST /admin/users) — check up front
        # rather than letting a duplicate raise an uncaught IntegrityError.
        if await admin_repo.get_by_email(email) is not None:
            print(f"Error: an admin with e-mail '{email}' already exists.", file=sys.stderr)
            return 1

        admin_user = await admin_repo.create(
            AdminUser(tenant_id=tenant.id, email=email, password_hash=hash_key(password))
        )

        print(f"Admin created for tenant '{tenant.name}' ({tenant.id}).")
        print(f"Login e-mail: {admin_user.email}")
        return 0


def run() -> None:
    sys.exit(asyncio.run(main()))


if __name__ == "__main__":
    run()
