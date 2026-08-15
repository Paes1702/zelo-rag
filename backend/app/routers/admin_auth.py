from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_db
from app.deps import SESSION_COOKIE_NAME, SESSION_TTL, get_current_admin_user
from app.models.admin_user import AdminUser
from app.rate_limit import login_rate_limiter
from app.repositories.admin_session_repo import AdminSessionRepository
from app.repositories.admin_user_repo import AdminUserRepository
from app.schemas.admin import AdminLoginRequest, AdminUserResponse
from app.security import generate_session_token, hash_key, verify_key

router = APIRouter(prefix="/admin", tags=["admin-auth"])

# Hash de uma senha fictícia, calculado uma única vez na importação do módulo.
# Usado como alvo do verify_key quando o e-mail não existe, pra que a chamada
# argon2 (lenta e memory-hard) sempre rode — com ou sem admin_user — e o tempo
# de resposta não vaze quais e-mails estão cadastrados (mesma disciplina de
# hmac.compare_digest em deps.py::require_master_key).
_DUMMY_PASSWORD_HASH = hash_key("dummy-password-for-timing-safety")


@router.post("/login")
async def login(payload: AdminLoginRequest, response: Response, db: AsyncSession = Depends(get_db)):
    rate_limit_token = login_rate_limiter.check(payload.email)
    admin_user = await AdminUserRepository(db).get_by_email(payload.email)
    password_hash = admin_user.password_hash if admin_user is not None else _DUMMY_PASSWORD_HASH
    password_ok = verify_key(payload.password, password_hash)
    # Mesma resposta pra e-mail inexistente e senha errada — não vaza qual dos
    # dois estava incorreto. verify_key roda sempre, mesmo com admin_user None,
    # pra não vazar por timing quais e-mails existem (ver _DUMMY_PASSWORD_HASH).
    if admin_user is None or not password_ok:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "E-mail ou senha inválidos")

    # A successful login must not count against the rate-limit budget: only
    # failed attempts represent an actual credential guess. Without this, an
    # attacker who knows an admin's e-mail could lock that admin out of the
    # panel indefinitely just by sending 5 requests every 5 minutes — no
    # correct credentials needed, since check() above counts every attempt
    # including successful ones. check() still runs first (unconditionally,
    # before any DB/argon2 work), so a flood of attempts is still rejected
    # cheaply regardless of outcome. Releasing by this request's own token
    # (not just "the most recent hit") matters because the `await` above can
    # let another request for the same e-mail record its own hit in between.
    login_rate_limiter.release(payload.email, rate_limit_token)

    token = generate_session_token()
    expires_at = datetime.now(timezone.utc) + SESSION_TTL
    await AdminSessionRepository(db).create(admin_user.id, token, expires_at)

    response.set_cookie(
        SESSION_COOKIE_NAME,
        token,
        httponly=True,
        samesite="lax",
        secure=settings.session_cookie_secure,
        path="/",
        max_age=int(SESSION_TTL.total_seconds()),
    )
    return {"email": admin_user.email}


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    response: Response,
    zelo_session: str | None = Cookie(default=None),
    db: AsyncSession = Depends(get_db),
    _admin_user=Depends(get_current_admin_user),
):
    if zelo_session is not None:
        await AdminSessionRepository(db).delete_by_token(zelo_session)
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")


@router.get("/me", response_model=AdminUserResponse)
async def get_me(admin_user: AdminUser = Depends(get_current_admin_user)):
    # Não faz parte da lista explícita de endpoints do brief da Task 6, mas é
    # o único jeito de exercitar get_current_admin_user via HTTP real sem
    # tocar em tenants.py (que só migra pra sessão na Task 8) — ver nota no
    # relatório da Task 6 sobre esse desvio.
    return AdminUserResponse.model_validate(admin_user)
