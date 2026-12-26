"""State-machine loop ИИ-агента (AgentRunner) с бюджетом до 4 вызовов и 2 repair."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.events import AgentStepCollector, sanitize_public_agent_event

# Сохраняем прежние импорты для прямых вызовов из app.agent.runner.
from app.agent.guardrails import (  # noqa: F401
    _ALREADY_SAVED_REASON,
    _DRAFT_ACTION,
    _DRAFT_CLAIM,
    _DRAFT_REQUEST,
    _FALSE_UNREAD_CLAIM,
    _FIELD_ACTION,
    _MATERIAL_CODE_MENTION_RE,
    _NO_DRAFT_REASON,
    _NO_DRAFT_REQUEST,
    _RESEARCH_CONCLUSIONS_REQUEST,
    _SMARTER_COMPLETED_FACT_RE,
    _SMARTER_COMPLETED_NEG_OR_FUTURE_PREFIX_RE,
    _SMARTER_INVALID_PREMISE_REPLY_RE,
    _SMARTER_PLANNED_MARKER_RE,
    _SMARTER_SUFFICIENT_REPLY_RE,
    _TEXT_ONLY_PROPOSAL_CLAIM,
    _all_sources_already_covered,
    _draft_violation,
    _has_completed_fact_assertion,
    _has_context,
    _has_new_research_finding,
    _has_smarter_planned_as_fact,
    _iter_str_values,
    _requested_conducted_codes,
    _saved_finding_source_codes,
)
from app.agent.policies import (  # noqa: F401
    _INLINE_LIST_COLON_RE,
    _LIST_ITEM_PREFIX_RE,
    _MODE_ACTION_FORMS,
    _MODE_ACTION_RE,
    _MODE_ITEM_TITLE_RE,
    _MODE_LABELS_RU,
    _MODE_NEGATED_OBJECT_RE,
    _MODE_OBJECT_SEPARATOR_RE,
    _MODE_SOURCE_MODIFIER,
    _MODE_SOURCE_RE,
    _MODE_SOURCE_TARGET,
    _MODE_TARGET_PATTERNS,
    _MODE_TARGETS,
    _QUESTION_END_RE,
    _SMARTER_CHUNK_SPLIT_RE,
    _SMARTER_EXPLICIT_FOR_PREFIX,
    _SMARTER_FIELD_ACTION_FORMS,
    _SMARTER_FIELD_ACTION_RE,
    _SMARTER_FIELD_LABELS,
    _SMARTER_FIELD_SOURCE_MODIFIER,
    _SMARTER_FIELD_SOURCE_RE,
    _SMARTER_FIELD_SOURCE_TARGET,
    _SMARTER_FIELD_TARGET_PATTERNS,
    _SMARTER_FIELD_TARGETS,
    _SMARTER_MEASUREMENT_TERMS,
    _SMARTER_PROXY_OR_EXPLAIN_RE,
    _SMARTER_PROXY_TERMS,
    _SMARTER_QUOTED_TITLE_RE,
    _SMARTER_READY_DRAFT_RE,
    _SMARTER_SEGMENT_SPLIT_RE,
    _STANDALONE_NUMBER_MARKER_RE,
    _analyze_smarter_field_request,
    _analyze_target_mode_request,
    _clean_smarter_segment,
    _detect_explicit_target_mode_conflict,
    _extract_action_targets,
    _first_question_only,
    _limit_envelope_to_single_question,
    _normalize_smarter_ladder_envelope,
    _split_reply_segments,
    _strip_source_phrase,
    check_context_conflict,
)
from app.agent.repair import (  # noqa: F401
    _STATIC_SECURITY_REPAIR_HINT,
    _append_final_repair_hint,
    _build_safe_repair_message,
    _build_strict_envelope_response_format,
    _safe_assistant_tool_call_arguments,
)
from app.agent.tools import ToolContext, ToolRegistry, create_step12_tool_registry, validate_draft
from app.config import Settings
from app.core.errors import AppError
from app.llm.base import (
    AgentTurnResult,
    ChatCompletionRequest,
    ChatCompletionResponse,
    FunctionCallMode,
    InsufficientRemainingTimeError,
    LLMRequest,
    TurnTelemetry,
)
from app.llm.gateway import LLMGateway
from app.llm.parser import EvidenceQuoteMismatch
from app.llm.prompts import (
    PROMPT_VERSION,
    build_initial_messages,
    enforce_input_budget,
    generate_turn_nonce,
    scan_untrusted_inputs,
)
from app.schemas.dialog import AIEnvelope

__all__ = [
    "MAX_JSON_REPAIR_ATTEMPTS",
    "MAX_MODEL_REQUESTS",
    "MIN_NEXT_CALL_REMAINING_S",
    "MIN_REPAIR_REMAINING_S",
    "AgentRunner",
]

MAX_MODEL_REQUESTS: Final[int] = 4
MAX_JSON_REPAIR_ATTEMPTS: Final[int] = 2
MIN_NEXT_CALL_REMAINING_S: Final[float] = 20.0
MIN_REPAIR_REMAINING_S: Final[float] = 10.0


def _direct_smarter(request: LLMRequest) -> bool:
    """Самодостаточный запрос семи полей можно сразу передать на синтез."""
    if request.mode != "smarter" or request.active_field or request.requested_material_ids:
        return False
    text = request.user_message.casefold()
    if re.search(
        r"материал|источник|интервью|исследован|артефакт|цитат|документ|файл|\bm\d+\b", text
    ):
        return False
    return bool(
        re.search(r"\b(?:сформиру|заполн|подготов|состав|пересобер|сдела)\w*", text)
        and re.search(r"\b(?:7|семь|все)\s+пол(?:ей|я)\b", text)
        and len(re.findall(r"\d+", text)) >= 2
    )


class AgentRunner:
    """Координирует многошаговый цикл модели и инструментов в рамках бюджета и дедлайна."""

    def __init__(
        self,
        gateway: LLMGateway,
        settings: Settings,
        registry: ToolRegistry | None = None,
    ) -> None:
        self._gateway = gateway
        self._settings = settings
        self._registry = registry or create_step12_tool_registry()

    async def run_turn(
        self,
        llm_request: LLMRequest,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        owner_id: str,
        deadline: float,
        telemetry: TurnTelemetry | None = None,
        accept_meta: dict[str, Any] | None = None,
        on_event: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
    ) -> AgentTurnResult:
        """Выполняет один логический ход тренера от сборки контекста до валидного AIEnvelope."""
        resolved_telemetry = telemetry if telemetry is not None else TurnTelemetry()
        reply = check_context_conflict(llm_request)
        if reply is not None:
            return AgentTurnResult(
                envelope=AIEnvelope(
                    mode=llm_request.mode,
                    reply=reply,
                    questions=[],
                    quick_replies=[],
                    draft=None,
                ),
                model_id=self._settings.active_llm_model,
                prompt_version=PROMPT_VERSION,
                telemetry=resolved_telemetry,
                context_conflict=True,
            )

        loop = asyncio.get_running_loop()
        turn_nonce = generate_turn_nonce()

        messages = build_initial_messages(llm_request, nonce=turn_nonce)
        scan_result = scan_untrusted_inputs(llm_request)
        if scan_result.injection_flagged:
            resolved_telemetry.injection_flagged = True
        untrusted_urls: list[str] = list(scan_result.untrusted_urls)
        seen_urls: set[str] = set(untrusted_urls)

        ctx = ToolContext(
            session_factory=session_factory,
            project_id=llm_request.project_id,
            owner_id=owner_id,
            turn_nonce=turn_nonce,
            max_material_chars_per_source=self._settings.llm_max_material_chars_per_source,
            remaining_material_chars=self._settings.llm_max_total_material_chars,
            mode=llm_request.mode,
        )
        collector = AgentStepCollector()
        functions = [] if _direct_smarter(llm_request) else self._registry.function_specs()
        session_id = f"{llm_request.project_id}:{llm_request.dialog_id}"
        response_format_none = (
            _build_strict_envelope_response_format() if self._settings.llm_use_json_schema else None
        )

        # Фаза A: проактивная подготовка авторизации до входа в семафор провайдера.
        await self._gateway.prepare_auth(deadline=deadline)

        is_canvas_full = llm_request.mode == "canvas" and not (
            llm_request.active_field and llm_request.active_field.strip()
        )
        effective_max_requests = 5 if is_canvas_full else MAX_MODEL_REQUESTS
        requests_used = 0
        repair_attempts_used = 0
        get_artifact_calls = 0
        search_materials_calls = 0
        desired_fc: FunctionCallMode = "auto" if functions else "none"
        functions_state_ids: list[str] = []
        pending_repair_error: AppError | None = None
        empty_material_read = False
        last_model_id = self._settings.active_llm_model

        async def emit_event(
            raw_event: dict[str, Any],
            *,
            allowed_tools: frozenset[str] = frozenset(),
        ) -> None:
            if on_event is None:
                return
            event = sanitize_public_agent_event(
                raw_event,
                allowed_tools=allowed_tools,
                forbidden_tokens=(turn_nonce, *functions_state_ids),
            )
            if event is None:
                return
            try:
                await on_event(event)
            except asyncio.CancelledError:
                raise
            except Exception:
                # Сбой доставки события не прерывает выполнение хода.
                pass

        if on_event is not None:
            await emit_event({"type": "status", "status": "thinking"})
        while True:
            logical_step_index = requests_used
            is_repair_step = desired_fc == "none" and pending_repair_error is not None
            if on_event is not None:
                if pending_repair_error is not None:
                    await emit_event({"type": "status", "status": "repairing"})
                elif desired_fc == "none":
                    await emit_event({"type": "status", "status": "synthesizing"})
            step_min_remaining_s = (
                0.0
                if logical_step_index == 0
                else (MIN_REPAIR_REMAINING_S if is_repair_step else MIN_NEXT_CALL_REMAINING_S)
            )

            chat_request = ChatCompletionRequest(
                messages=messages,
                session_id=session_id,
                function_call=desired_fc,
                functions=functions,
                max_tokens=self._settings.llm_max_tokens,
                response_format=response_format_none if desired_fc == "none" else None,
                temperature=0.1
                if desired_fc == "none"
                or llm_request.mode in {"research_analysis", "smarter", "backlog", "story_map"}
                else None,
            )
            synthesis_event: asyncio.Task[None] | None = None

            def _before_physical_send(
                req: ChatCompletionRequest,
                is_auth_retry: bool,
                *,
                step_idx: int = logical_step_index,
                step_min_s: float = step_min_remaining_s,
            ) -> None:
                nonlocal messages, requests_used, synthesis_event
                remaining = deadline - loop.time()
                # (а) Абсолютный дедлайн исчерпан -> 504
                if remaining <= 0.0:
                    raise TimeoutError("Истёк дедлайн хода перед отправкой запроса модели")
                # (б) 1-й логический шаг при 0 < rem < 20 с: даунгрейд auto -> none
                if (
                    step_idx == 0
                    and 0.0 < remaining < MIN_NEXT_CALL_REMAINING_S
                    and req.function_call == "auto"
                ):
                    req.function_call = "none"
                    if response_format_none is not None:
                        req.response_format = response_format_none
                    if on_event is not None and synthesis_event is None:
                        # Синхронный хук запускает доставку события параллельно с запросом.
                        synthesis_event = asyncio.create_task(
                            emit_event({"type": "status", "status": "synthesizing"})
                        )
                # (в) Следующие шаги требуют >= 20 с (для чистого repair достаточно >= 10 с)
                if step_idx >= 1 and remaining < step_min_s:
                    raise InsufficientRemainingTimeError()
                # (г) Бюджет входного контекста до списания S1
                budget_res = enforce_input_budget(
                    req,
                    requested_material_ids=llm_request.requested_material_ids,
                    read_source_codes=ctx.read_source_codes,
                    read_source_slices=ctx.read_source_slices,
                    nonce=turn_nonce,
                )
                ctx.read_source_slices = budget_res.read_source_slices
                messages = req.messages
                # (д) Списание S1 только для первичной физической отправки логического шага
                if not is_auth_retry:
                    requests_used += 1
                    resolved_telemetry.model_requests_cnt += 1

            try:
                response: ChatCompletionResponse = await self._gateway.call_model(
                    chat_request,
                    deadline=deadline,
                    min_remaining_s=step_min_remaining_s,
                    telemetry=resolved_telemetry,
                    accept_meta=accept_meta,
                    before_physical_send=_before_physical_send,
                )
            except BaseException as exc:
                if synthesis_event is not None:
                    synthesis_event.cancel()
                    with suppress(asyncio.CancelledError):
                        await synthesis_event
                if isinstance(exc, InsufficientRemainingTimeError):
                    if pending_repair_error is not None:
                        raise pending_repair_error from exc
                    raise TimeoutError(
                        "Недостаточно оставшегося времени для продолжения хода"
                    ) from exc
                raise
            if synthesis_event is not None:
                await synthesis_event

            if response.model_id:
                last_model_id = response.model_id
            if (
                response.functions_state_id
                and response.functions_state_id not in functions_state_ids
            ):
                functions_state_ids.append(response.functions_state_id)
            if (
                response.tool_call is not None
                and response.tool_call.state_id
                and response.tool_call.state_id not in functions_state_ids
            ):
                functions_state_ids.append(response.tool_call.state_id)

            actually_sent_fc = chat_request.function_call

            if response.finish_reason == "blacklist":
                raise AppError(
                    code="LLM_REFUSED",
                    message="Запрос отклонён модерацией модели",
                    status_code=422,
                    details={},
                )

            if actually_sent_fc == "auto":
                if response.finish_reason == "function_call":
                    tool_call = response.tool_call
                    if tool_call is None:
                        tool_name = ""
                        raw_args: dict[str, Any] | str = {}
                        state_id = response.functions_state_id
                    else:
                        tool_name = tool_call.name
                        raw_args = tool_call.arguments
                        state_id = tool_call.state_id or response.functions_state_id

                    is_registered_tool = self._registry.has_tool(tool_name)
                    public_tool_name = tool_name if is_registered_tool else "unknown"
                    safe_args_for_history = _safe_assistant_tool_call_arguments(raw_args)
                    label_ru = (
                        self._registry.label_for(
                            tool_name,
                            safe_args_for_history if safe_args_for_history else None,
                        )
                        if is_registered_tool
                        else "Выполняю чтение проектных данных"
                    )
                    collector.record_step_started(public_tool_name, label_ru)

                    live_tool = on_event is not None and is_registered_tool
                    if live_tool:
                        await emit_event({"type": "status", "status": "tool_call"})
                        await emit_event(
                            {
                                "type": "step_started",
                                "tool_name": tool_name,
                                "label_ru": self._registry.label_for(tool_name),
                            },
                            allowed_tools=frozenset({tool_name}),
                        )

                    async with asyncio.timeout_at(deadline):
                        dispatch_res = await self._registry.dispatch(tool_name, raw_args, ctx)

                    if tool_name == "get_materials":
                        empty_material_read = dispatch_res.status == "empty"
                    if dispatch_res.injection_flagged:
                        resolved_telemetry.injection_flagged = True
                    for url in dispatch_res.untrusted_urls:
                        if url not in seen_urls:
                            seen_urls.add(url)
                            untrusted_urls.append(url)
                    if dispatch_res.status in {"ok", "empty"} and tool_name:
                        resolved_telemetry.tools_called.append(tool_name)

                    collector.record_tool_result(
                        public_tool_name,
                        status=dispatch_res.status,
                        source_codes=dispatch_res.source_codes,
                        duration_ms=dispatch_res.duration_ms,
                    )
                    if live_tool:
                        await emit_event(
                            {
                                "type": "tool_result",
                                "tool_name": tool_name,
                                "source_codes": dispatch_res.source_codes,
                                "duration_ms": dispatch_res.duration_ms,
                            },
                            allowed_tools=frozenset({tool_name}),
                        )

                    assistant_msg: dict[str, Any] = {
                        "role": "assistant",
                        "content": "",
                        "function_call": {
                            "name": tool_name,
                            "arguments": safe_args_for_history,
                        },
                    }
                    if state_id:
                        assistant_msg["functions_state_id"] = state_id
                    messages.append(assistant_msg)
                    messages.append(
                        {
                            "role": "function",
                            "name": tool_name,
                            "content": dispatch_res.content_json,
                        }
                    )

                    if tool_name == "get_artifact" and dispatch_res.status in {"ok", "empty"}:
                        get_artifact_calls += 1
                    allow_search_followup = False
                    if (
                        tool_name == "search_materials"
                        and dispatch_res.status == "ok"
                        and search_materials_calls == 0
                    ):
                        search_materials_calls += 1
                        effective_max_requests = min(effective_max_requests + 1, 5)
                        allow_search_followup = True

                    if requests_used >= effective_max_requests:
                        raise AppError(
                            code="LLM_INVALID_JSON",
                            message="Исчерпан бюджет вызовов модели после шага инструмента",
                            status_code=502,
                            details={
                                "reason": "budget_exhausted",
                                "violations": ["BUDGET_EXHAUSTED"],
                            },
                        )

                    pending_repair_error = None
                    if dispatch_res.status in {"ok", "empty"}:
                        if allow_search_followup or (
                            is_canvas_full
                            and tool_name == "get_artifact"
                            and get_artifact_calls < 3
                            and (effective_max_requests - requests_used) > 2
                        ):
                            desired_fc = "auto"
                        else:
                            desired_fc = "none"
                    else:
                        if is_canvas_full and (effective_max_requests - requests_used) > 2:
                            desired_fc = "auto"
                        else:
                            desired_fc = "auto" if requests_used == 1 else "none"
                    continue

                if response.finish_reason == "error":
                    if requests_used >= effective_max_requests:
                        raise AppError(
                            code="LLM_PROVIDER_ERROR",
                            message="Провайдер модели вернул ошибку генерации",
                            status_code=502,
                        )
                    pending_repair_error = None
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                "Предыдущий шаг завершился временной ошибкой провайдера. "
                                "Дай итоговый ответ строго одним JSON-объектом без инструментов."
                            ),
                        }
                    )
                    desired_fc = "none"
                    continue

                if response.finish_reason == "length" or response.text is None:
                    length_err = AppError(
                        code="LLM_INVALID_JSON",
                        message="Ответ модели не завершён из-за лимита токенов или пуст",
                        status_code=502,
                        details={"reason": "length_limit", "violations": ["MAX_TOKENS_REACHED"]},
                    )
                    if (
                        requests_used >= effective_max_requests
                        or repair_attempts_used >= MAX_JSON_REPAIR_ATTEMPTS
                    ):
                        raise length_err
                    repair_attempts_used += 1
                    pending_repair_error = length_err
                    resolved_telemetry.repair_triggered = True
                    messages.append(
                        {
                            "role": "user",
                            "content": _append_final_repair_hint(
                                "Твой ответ был оборван по длине. Сформируй более краткий "
                                "завершённый JSON-объект по контракту AIEnvelope.",
                                repair_attempts_used,
                            ),
                        }
                    )
                    desired_fc = "none"
                    continue

            else:
                # Ветка фактически отправленного function_call == "none"
                if response.finish_reason == "error":
                    provider_err = AppError(
                        code="LLM_PROVIDER_ERROR",
                        message="Провайдер модели вернул ошибку на шаге синтеза",
                        status_code=502,
                    )
                    if (
                        requests_used >= effective_max_requests
                        or repair_attempts_used >= MAX_JSON_REPAIR_ATTEMPTS
                    ):
                        raise provider_err
                    repair_attempts_used += 1
                    pending_repair_error = provider_err
                    resolved_telemetry.repair_triggered = True
                    messages.append(
                        {
                            "role": "user",
                            "content": _append_final_repair_hint(
                                "Предыдущий шаг синтеза завершился временной ошибкой провайдера. "
                                "Повтори и верни строго один короткий валидный JSON-объект "
                                "AIEnvelope без вызова инструментов.",
                                repair_attempts_used,
                            ),
                        }
                    )
                    desired_fc = "none"
                    continue

                if response.finish_reason in {"function_call", "length"} or response.text is None:
                    none_err = AppError(
                        code="LLM_INVALID_JSON",
                        message="Модель не вернула завершённый текстовый JSON на шаге синтеза",
                        status_code=502,
                        details={
                            "reason": "invalid_synthesis_finish",
                            "violations": [f"FINISH_{response.finish_reason.upper()}"],
                        },
                    )
                    if (
                        requests_used >= effective_max_requests
                        or repair_attempts_used >= MAX_JSON_REPAIR_ATTEMPTS
                    ):
                        raise none_err
                    repair_attempts_used += 1
                    pending_repair_error = none_err
                    resolved_telemetry.repair_triggered = True
                    messages.append(
                        {
                            "role": "user",
                            "content": _append_final_repair_hint(
                                "Вызов инструментов на этом шаге запрещён. "
                                "Верни ровно один краткий валидный JSON-объект AIEnvelope.",
                                repair_attempts_used,
                            ),
                        }
                    )
                    desired_fc = "none"
                    continue

            # Финальная детерминированная проверка (для stop в обеих ветках)
            assert response.text is not None
            try:
                if loop.time() >= deadline:
                    raise TimeoutError("Истёк дедлайн перед локальной валидацией черновика")
                envelope = validate_draft(
                    raw_text=response.text,
                    requested_mode=llm_request.mode,
                    read_source_codes=set(ctx.read_source_codes),
                    read_source_slices=dict(ctx.read_source_slices),
                    current_artifact_data=llm_request.current_artifact_data,
                    turn_nonce=turn_nonce,
                    functions_state_ids=functions_state_ids,
                    untrusted_urls=untrusted_urls,
                    active_field=llm_request.active_field,
                    expected_target_id=llm_request.target_id,
                    allowed_result_urls=llm_request.allowed_result_urls,
                )
                if llm_request.style == "consultant" and envelope.draft is not None:
                    envelope = envelope.model_copy(update={"draft": None})
                envelope = _normalize_smarter_ladder_envelope(envelope, llm_request)
                violation = _draft_violation(
                    envelope,
                    llm_request,
                    ctx,
                    skip_required=resolved_telemetry.injection_flagged or empty_material_read,
                    materials_tool_called="get_materials" in resolved_telemetry.tools_called,
                )
                if violation:
                    raise AppError(
                        code="LLM_INVALID_JSON",
                        message="Модель не вернула черновик для запрошенной правки",
                        status_code=502,
                        details={"reason": "draft_post_validation", "violations": [violation]},
                    )
                break
            except AppError as val_err:
                if (
                    val_err.code == "LLM_REFUSED"
                    or requests_used >= effective_max_requests
                    or repair_attempts_used >= MAX_JSON_REPAIR_ATTEMPTS
                ):
                    raise
                repair_attempts_used += 1
                pending_repair_error = val_err
                resolved_telemetry.repair_triggered = True
                val_details = val_err.details if isinstance(val_err.details, dict) else {}
                val_violations = val_details.get("violations")
                conducted_needed = _requested_conducted_codes(llm_request)
                err_sources = val_details.get("source_ids")
                source_codes_in_err = (
                    [
                        str(code).strip().upper()
                        for code in err_sources
                        if isinstance(code, str) and str(code).strip().upper() in conducted_needed
                    ]
                    if isinstance(err_sources, list)
                    else []
                )
                allow_tool_retry = (
                    requests_used == 1
                    and actually_sent_fc == "auto"
                    and (
                        llm_request.mode == "research_analysis"
                        or (
                            llm_request.mode != "general"
                            and bool(llm_request.requested_material_ids)
                        )
                    )
                    and "get_materials" not in resolved_telemetry.tools_called
                    and not empty_material_read
                    and (
                        (
                            isinstance(val_violations, list)
                            and "MATERIALS_READ_REQUIRED" in val_violations
                            and bool(conducted_needed)
                        )
                        or (val_err.code == "SOURCE_NOT_IN_PROJECT" and bool(source_codes_in_err))
                    )
                )
                codes_for_tool_retry = (
                    conducted_needed
                    if allow_tool_retry
                    and isinstance(val_violations, list)
                    and "MATERIALS_READ_REQUIRED" in val_violations
                    else (source_codes_in_err if allow_tool_retry else [])
                )
                is_security_leak = val_details.get("reason") == "output_security_violation"
                previous_content = response.text
                if is_security_leak:
                    previous_content = "[скрыто политикой безопасности]"
                elif isinstance(val_err, EvidenceQuoteMismatch):
                    previous_content = "[цитата не прошла проверку]"
                elif val_details.get("reason") == "list_diff_guard":
                    previous_content = "[черновик нарушил сохранность списка]"
                elif val_err.code == "SOURCE_NOT_IN_PROJECT":
                    previous_content = "[ответ сослался на непрочитанные материалы]"
                elif len(previous_content) > 1200:
                    previous_content = f"{previous_content[:1200]}…[сокращено]"
                messages.append({"role": "assistant", "content": previous_content})
                messages.append(
                    {
                        "role": "user",
                        "content": _build_safe_repair_message(
                            val_err,
                            ctx,
                            llm_request.active_field,
                            conducted_codes_to_read=codes_for_tool_retry or None,
                            repair_attempt=repair_attempts_used,
                        ),
                    }
                )
                desired_fc = "auto" if allow_tool_retry else "none"

        forbidden = (turn_nonce, *functions_state_ids)
        return AgentTurnResult(
            envelope=envelope,
            model_id=last_model_id,
            prompt_version=PROMPT_VERSION,
            read_source_codes=set(ctx.read_source_codes),
            agent_steps=collector.to_steps(forbidden_tokens=forbidden),
            telemetry=resolved_telemetry,
        )
