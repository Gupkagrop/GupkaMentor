"""Персональные приглашения на регистрацию через Resend."""

import hmac
import secrets
from datetime import timedelta

import httpx
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.core.errors import AppError
from app.schemas.auth import RegistrationPolicy
from app.services.quotas import KEY_REGISTRATION_MODE, get_runtime_value
from app.storage.database import begin_immediate
from app.storage.models import RegistrationInvitation as Invite
from app.storage.models import User, utc_now

LIFETIME = timedelta(days=7)


async def policy(session: AsyncSession, settings: Settings) -> RegistrationPolicy:
    mode = await get_runtime_value(session, KEY_REGISTRATION_MODE, "env")
    if mode == "closed":
        return RegistrationPolicy(mode="closed")
    required = mode == "invite_only" or (
        mode != "open" and settings.registration_invite_code is not None
    )
    return RegistrationPolicy(mode="invite_only" if required else "open")


def digest(settings: Settings, value: str) -> str:
    return hmac.digest(
        settings.jwt_secret.encode(), ("registration:" + value).encode(), "sha256"
    ).hex()


async def check_access(
    session: AsyncSession,
    settings: Settings,
    email: str,
    code: str | None,
    *,
    consume: bool = False,
) -> None:
    mode = (await policy(session, settings)).mode
    if mode == "closed":
        raise AppError(
            "REGISTRATION_CLOSED", "Регистрация новых пользователей временно закрыта", 403
        )
    master = settings.registration_invite_code
    recipient = digest(settings, email)
    if mode == "invite_only" and not (
        master and hmac.compare_digest((code or "").encode(), master.encode())
    ):
        invite = await session.scalar(
            select(Invite)
            .join(User)
            .where(
                Invite.digest == digest(settings, "code:" + (code or "")),
                Invite.recipient == recipient,
                Invite.created_at > utc_now() - LIFETIME,
                Invite.used.is_(False),
                User.email_verified_at.is_not(None),
                (User.banned_until.is_(None)) | (User.banned_until <= utc_now()),
            )
        )
        if not invite:
            raise AppError(
                "REGISTRATION_INVITE_REQUIRED",
                "Проверьте код приглашения и адрес почты. Персональный код действует 7 дней.",
                403,
            )
    if consume:
        await session.execute(update(Invite).where(Invite.recipient == recipient).values(used=True))


async def deliver(settings: Settings, email: str, code: str) -> None:
    key = settings.resend_api_key
    if not key or not settings.resend_from_email:
        raise AppError("EMAIL_UNAVAILABLE", "Отправка писем недоступна", 503)
    url = settings.cors_origin_list[0].rstrip("/") + "/register"
    try:
        async with httpx.AsyncClient(timeout=10, trust_env=False) as client:
            response = await client.post(
                "https://api.resend.com/emails",
                headers={"Authorization": "Bearer " + key.get_secret_value()},
                json={
                    "from": settings.resend_from_email,
                    "to": [email],
                    "subject": "Приглашение в GupkaMentor",
                    "text": (
                        f"Вас пригласили в GupkaMentor. Откройте {url} "
                        "и зарегистрируйтесь с этой почтой.\n\n"
                        f"Ваш одноразовый код: {code}\nСрок действия — 7 дней.\n\n"
                        "Если вы не ждали приглашения, проигнорируйте письмо."
                    ),
                },
            )
            response.raise_for_status()
    except httpx.HTTPError as exc:
        raise AppError(
            "INVITATION_SEND_FAILED", "Не удалось отправить приглашение. Попробуйте позже.", 502
        ) from exc


async def reserve(
    session: AsyncSession, sender: User, settings: Settings, email: str, code: str
) -> None:
    if (await policy(session, settings)).mode == "closed":
        raise AppError("REGISTRATION_CLOSED", "Регистрация закрыта", 403)
    now = utc_now()
    await session.execute(delete(Invite).where(Invite.created_at <= now - LIFETIME))
    recent = Invite.created_at > now - timedelta(days=1)
    count = await session.scalar(
        select(func.count()).select_from(Invite).where(recent, Invite.sender_id == sender.id)
    )
    if (count or 0) >= 5:
        raise AppError("INVITE_LIMIT", "Можно отправить до 5 приглашений за 24 часа.", 429)
    recipient = digest(settings, email)
    if await session.scalar(select(Invite.digest).where(Invite.recipient == recipient, recent)):
        raise AppError(
            "INVITE_COOLDOWN", "На этот адрес уже отправляли приглашение за последние сутки.", 429
        )
    session.add(
        Invite(sender_id=sender.id, recipient=recipient, digest=digest(settings, "code:" + code))
    )


async def invite(
    factory: async_sessionmaker[AsyncSession], settings: Settings, user: User, email: str
) -> None:
    if not user.email_verified_at:
        raise AppError("EMAIL_NOT_VERIFIED", "Сначала подтвердите почту в настройках.", 403)
    if email == user.email:
        raise AppError("INVITE_SELF", "Укажите почту другого человека.", 422)
    code = secrets.token_hex(8)
    async with begin_immediate(factory) as session:
        await reserve(session, user, settings, email, code)
        existing = await session.scalar(select(User.id).where(User.email == email))
    if existing:
        return
    try:
        await deliver(settings, email, code)
    except AppError:
        async with begin_immediate(factory) as session:
            await session.execute(
                delete(Invite).where(Invite.digest == digest(settings, "code:" + code))
            )
        raise
