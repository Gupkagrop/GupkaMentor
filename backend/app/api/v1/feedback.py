"""Маршруты оценок ответов ИИ (up/down) и пользовательских обращений обратной связи."""

from fastapi import APIRouter, Response, status

from app.api.deps import RateLimiterDep, SessionFactoryDep, SettingsDep
from app.core.errors import COMMON_ERROR_RESPONSES
from app.core.security import CurrentUserDep
from app.services.feedback import (
    AiFeedbackOut,
    AiFeedbackSource,
    AiFeedbackUpsertRequest,
    UserFeedbackCreateRequest,
    UserFeedbackReportOut,
    create_user_feedback_report,
    delete_ai_feedback,
    upsert_ai_feedback,
)

router = APIRouter(prefix="/api/v1/feedback", tags=["feedback"], responses=COMMON_ERROR_RESPONSES)

_FEEDBACK_REPORTS_LIMIT_PER_HOUR = 10
_HOUR_SECONDS = 3600.0


@router.put("/ai")
async def put_ai_feedback(
    payload: AiFeedbackUpsertRequest,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> AiFeedbackOut:
    """Ставит или обновляет оценку (up/down) собственного ответа ассистента."""
    return await upsert_ai_feedback(session_factory, current_user.id, payload)


@router.delete("/ai/{source}/{message_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_ai_feedback(
    source: AiFeedbackSource,
    message_id: str,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> Response:
    """Снимает пользовательскую оценку ответа ассистента."""
    await delete_ai_feedback(session_factory, current_user.id, source, message_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/reports", status_code=status.HTTP_201_CREATED)
async def post_feedback_report(
    payload: UserFeedbackCreateRequest,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    rate_limiter: RateLimiterDep,
    settings: SettingsDep,
) -> UserFeedbackReportOut:
    """Принимает обращение пользователя (ошибка, идея, UX) с лимитом 10 в час."""
    rate_limiter.check_window_limit(
        "feedback_reports",
        current_user.id,
        _FEEDBACK_REPORTS_LIMIT_PER_HOUR,
        _HOUR_SECONDS,
        enabled=settings.rate_limit_enabled,
    )
    return await create_user_feedback_report(session_factory, current_user.id, payload)
