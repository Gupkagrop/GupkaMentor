"""Сервисный слой регистрации и входа пользователей с защитой от DoS на Argon2 и перебора."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.core.concurrency import RuntimeLocks
from app.core.errors import AppError
from app.core.rate_limit import RateLimiter
from app.core.security import check_account_ban, create_access_token, hash_password, verify_password
from app.schemas.auth import AuthTokenResponse, LoginRequest, RegisterRequest, UserOut
from app.services.invitations import check_access
from app.services.quotas import touch_user_activity
from app.storage.database import begin_immediate
from app.storage.models import User, utc_now

_DUMMY_HASH_HOLDER: list[str] = []


async def _get_dummy_password_hash(
    *,
    locks: RuntimeLocks | None = None,
    timeout_s: float = 2.0,
) -> str:
    """Лениво вычисляет фиктивный Argon2-хэш через общий семафор без блокировки event loop."""
    if not _DUMMY_HASH_HOLDER:
        computed = await hash_password(
            "dummy-timing-shield-password",
            locks=locks,
            timeout_s=timeout_s,
        )
        if not _DUMMY_HASH_HOLDER:
            _DUMMY_HASH_HOLDER.append(computed)
    return _DUMMY_HASH_HOLDER[0]


def check_email_domain(normalized_email: str, settings: Settings) -> None:
    allowed_domains = settings.allowed_email_domain_set
    if allowed_domains:
        domain = normalized_email.partition("@")[2].lower()
        if domain not in allowed_domains:
            raise AppError(
                code="REGISTRATION_DOMAIN_NOT_ALLOWED",
                message="Регистрация для данного почтового домена недоступна",
                status_code=403,
            )


async def register_user(
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    payload: RegisterRequest,
    locks: RuntimeLocks | None = None,
) -> AuthTokenResponse:
    """Регистрирует пользователя: проверяет режим, инвайт/домен и дубль email до Argon2."""
    normalized_email = payload.email.strip().lower()
    if bool(payload.terms_version) != bool(payload.privacy_version):
        raise AppError("LEGAL_ACCEPTANCE_REQUIRED", "Подтвердите оба документа отдельно", 422)

    # Быстрая read-проверка режима и дубля до тяжёлого Argon2.
    async with session_factory() as read_session:
        await check_access(read_session, settings, normalized_email, payload.invite_code)
        check_email_domain(normalized_email, settings)
        precheck_id = await read_session.scalar(
            select(User.id).where(User.email == normalized_email)
        )
    if precheck_id is not None:
        raise AppError(
            code="EMAIL_ALREADY_EXISTS",
            message="Пользователь с таким email уже зарегистрирован",
            status_code=409,
        )

    # Хэширование Argon2 выполняется до BEGIN IMMEDIATE, чтобы не держать блокировку записи.
    password_hash = await hash_password(
        payload.password,
        locks=locks,
        timeout_s=settings.auth_argon2_wait_timeout_s,
    )

    async with begin_immediate(session_factory) as session:
        await check_access(session, settings, normalized_email, payload.invite_code, consume=True)
        existing_id = await session.scalar(select(User.id).where(User.email == normalized_email))
        if existing_id is not None:
            raise AppError(
                code="EMAIL_ALREADY_EXISTS",
                message="Пользователь с таким email уже зарегистрирован",
                status_code=409,
            )

        user = User(
            name=payload.name,
            email=normalized_email,
            password_hash=password_hash,
            terms_version=payload.terms_version,
            privacy_version=payload.privacy_version,
            legal_accepted_at=utc_now() if payload.terms_version else None,
        )
        session.add(user)
        try:
            await session.flush()
        except IntegrityError as exc:
            raise AppError(
                code="EMAIL_ALREADY_EXISTS",
                message="Пользователь с таким email уже зарегистрирован",
                status_code=409,
            ) from exc

    await touch_user_activity(session_factory, user.id, user.last_active_at)
    return account_session(user, settings)


async def login_user(
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    payload: LoginRequest,
    locks: RuntimeLocks | None = None,
    rate_limiter: RateLimiter | None = None,
) -> AuthTokenResponse:
    """Аутентифицирует пользователя с per-email backoff до Argon2."""
    criterion = User.email == payload.email if payload.email else User.username == payload.username
    async with session_factory() as session:
        user = await session.scalar(select(User).where(criterion))
    normalized_email = user.email if user else (payload.email or payload.username or "")
    if rate_limiter is not None:
        rate_limiter.check_login_backoff(normalized_email, enabled=settings.rate_limit_enabled)

    target_hash = (
        user.password_hash
        if user is not None
        else await _get_dummy_password_hash(
            locks=locks,
            timeout_s=settings.auth_argon2_wait_timeout_s,
        )
    )
    password_ok = await verify_password(
        payload.password,
        target_hash,
        locks=locks,
        timeout_s=settings.auth_argon2_wait_timeout_s,
    )
    if user is None or not password_ok:
        if rate_limiter is not None:
            rate_limiter.record_login_failure(
                normalized_email,
                threshold=settings.auth_login_backoff_threshold,
                enabled=settings.rate_limit_enabled,
            )
        raise AppError(
            code="AUTH_INVALID_CREDENTIALS",
            message="Неверный email, логин или пароль",
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
        )

    if rate_limiter is not None:
        rate_limiter.reset_login_failures(normalized_email)

    check_account_ban(user)
    await touch_user_activity(session_factory, user.id, user.last_active_at)
    return account_session(user, settings)


def account_profile(user: User, settings: Settings) -> UserOut:
    return UserOut.model_validate(user).model_copy(
        update={
            "is_admin": user.id in settings.admin_user_id_set,
            "email_verified": user.email_verified_at is not None,
            "email_codes_enabled": settings.email_codes_enabled,
        }
    )


def account_session(user: User, settings: Settings) -> AuthTokenResponse:
    return AuthTokenResponse(
        access_token=create_access_token(user.id, settings, user.auth_version),
        user=account_profile(user, settings),
    )


async def logout_user(
    session_factory: async_sessionmaker[AsyncSession],
    user: User,
) -> None:
    """Отзывает активные JWT пользователя инкрементом auth_version внутри BEGIN IMMEDIATE."""
    async with begin_immediate(session_factory) as session:
        fresh = await session.get(User, user.id)
        if fresh is None or fresh.auth_version != user.auth_version:
            raise AppError(
                code="AUTH_TOKEN_EXPIRED",
                message="Сессия завершена. Войдите повторно.",
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
        check_account_ban(fresh)
        fresh.auth_version += 1
