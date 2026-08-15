import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.deps import get_current_admin_user
from app.models.admin_user import AdminUser
from app.repositories.admin_session_repo import AdminSessionRepository
from app.repositories.admin_user_repo import AdminUserRepository
from app.schemas.admin import AdminCreateRequest, AdminPasswordResetRequest, AdminUserResponse
from app.security import hash_key

router = APIRouter(prefix="/admin/users", tags=["admin-users"])


async def _get_peer_or_404(admin_id: uuid.UUID, acting_admin: AdminUser, repo: AdminUserRepository) -> AdminUser:
    target = await repo.get_by_id(admin_id)
    if target is None or target.tenant_id != acting_admin.tenant_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Admin not found")
    return target


@router.get("", response_model=list[AdminUserResponse])
async def list_admins(
    acting_admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    admins = await AdminUserRepository(db).list_by_tenant(acting_admin.tenant_id)
    return [AdminUserResponse.model_validate(a) for a in admins]


@router.post("", response_model=AdminUserResponse)
async def create_admin(
    payload: AdminCreateRequest,
    acting_admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    repo = AdminUserRepository(db)
    if await repo.get_by_email(payload.email) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "E-mail já cadastrado")
    admin_user = await repo.create(
        AdminUser(tenant_id=acting_admin.tenant_id, email=payload.email, password_hash=hash_key(payload.password))
    )
    return AdminUserResponse.model_validate(admin_user)


@router.delete("/{admin_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_admin(
    admin_id: uuid.UUID,
    acting_admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    repo = AdminUserRepository(db)
    target = await _get_peer_or_404(admin_id, acting_admin, repo)
    if await repo.count_by_tenant(acting_admin.tenant_id) <= 1:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Não é possível remover o último admin da empresa")
    # Sessions must go first, explicitly: the FK also has ondelete="CASCADE"
    # now (defense in depth), but that's not something to depend on alone —
    # this is what actually revokes the removed admin's live sessions at the
    # moment of deletion, and it's what keeps this working the same way
    # regardless of database backend or FK configuration.
    await AdminSessionRepository(db).delete_all_for_admin(target.id)
    await repo.delete(target)


@router.post("/{admin_id}/reset-password", response_model=AdminUserResponse)
async def reset_password(
    admin_id: uuid.UUID,
    payload: AdminPasswordResetRequest,
    acting_admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    repo = AdminUserRepository(db)
    target = await _get_peer_or_404(admin_id, acting_admin, repo)
    updated = await repo.update_password(target, hash_key(payload.new_password))
    # A password reset must revoke any existing session for that admin —
    # otherwise a stolen/leaked session cookie keeps working for up to the
    # remaining sliding TTL, defeating the point of rotating the credential.
    await AdminSessionRepository(db).delete_all_for_admin(target.id)
    return AdminUserResponse.model_validate(updated)
