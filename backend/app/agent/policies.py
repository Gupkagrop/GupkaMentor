"""Правила выбора контекста и нормализации вопросов тренера."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Final

from app.llm.base import LLMRequest
from app.llm.prompts import count_consecutive_smarter_turns
from app.schemas.dialog import AIEnvelope, TrainerMode

_MODE_LABELS_RU: Final[dict[TrainerMode, str]] = {
    "general": "Общий режим",
    "ikr": "ИКР",
    "research_plan": "План исследований",
    "research_analysis": "Анализ исследований",
    "smarter": "SMARTER",
    "canvas": "Lean Canvas",
    "story_map": "User Story Map",
    "backlog": "Бэклог",
    "sprint": "Спринт",
    "team_review": "Встречи команды",
}
_MODE_TARGET_PATTERNS: Final[dict[TrainerMode, str]] = {
    "smarter": r"smarter|смартер\w*",
    "ikr": r"икр|идеальн\w+\s+конечн\w+\s+результат\w*",
    "canvas": r"(?:lean\s+)?canvas|(?:лин\s+)?канвас\w*",
    "story_map": r"user\s+story\s+map|usm|карт\w*\s+историй",
    "research_plan": r"план\w*\s+исследовани\w*",
    "research_analysis": r"анализ\w*\s+исследован\w*",
    "backlog": r"б[эе]клог\w*",
    "sprint": r"спринт\w*",
    "team_review": (
        r"встреч(?:а|у|и|е|ей|ам|ами|ах)\s+(?:команд\w*|демо|demo)|командн\w+\s+встреч\w*"
        r"|ретро(?:спектив\w*)?|(?<!запис[иью]\s)(?:демо|demo)|дейли"
    ),
}
_MODE_ACTION_FORMS = (
    r"(?:с?формиру|сформулиру)(?:й(?:те)?|ем|ешь|ете)|с?формировать|сформулировать",
    r"состав(?:ь(?:те)?|им|ишь|ите|ить|ляй(?:те)?|лять)",
    r"с?дела(?:й(?:те)?|ем|ешь|ете|ть)",
    r"созда(?:й(?:те)?|дим|шь|дите|ть|вай(?:те)?|вать)",
    r"заполн(?:и(?:те)?|им|ишь|ите|ить|яй(?:те)?|ять)",
    r"подготов(?:ь(?:те)?|им|ишь|ите|ить)|подготавлива(?:й(?:те)?|ть)",
    r"обнов(?:и(?:те)?|им|ишь|ите|ить|ляй(?:те)?|лять)",
    r"(?:пере)?соб(?:ери(?:те)?|рать|ер[её]м|ер[её]шь|ер[её]те|ирай(?:те)?|ирать)",
    r"напиш(?:и(?:те)?|ем|ешь|ете)|написать|пиши(?:те)?|писать",
    r"предложи(?:те|ть|м|шь)?|предлаг(?:ай(?:те)?|ать)",
)
_MODE_ACTION_RE = re.compile(
    r"\b(?P<neg>не\s+(?:(?:надо|нужно)\s+)?)?(?:" + "|".join(_MODE_ACTION_FORMS) + r")\b",
    re.IGNORECASE,
)
_MODE_SOURCE_MODIFIER = (
    r"(?:(?:сохран[её]нн|текущ|утвержд[её]нн|прошл|наш|проверк|уточнени"
    r"|обсуждени|результат|данн|основ|рамк|материал|итог)\w*|этого|этой|этих|уточнить)"
)
_MODE_SOURCE_TARGET = (
    rf"(?:{_MODE_SOURCE_MODIFIER}\s+){{0,2}}"
    rf"""(?:[:«„“"'()]\s*)*(?<!\w)(?:{"|".join(_MODE_TARGET_PATTERNS.values())})(?!\w)"""
    r"""(?:\s*[»”“"'()]+)?"""
)
_MODE_SOURCE_RE = re.compile(
    r"\b(?:по|из|для|ради|чтобы|о|об|про|на\s+основе|с\s+уч[её]том"
    r"|используя|применяя|взяв|опираясь\s+на|исходя\s+из|с\s+помощью|учитывая)\s+"
    rf"{_MODE_SOURCE_TARGET}(?:(?:\s+и\s+|\s*,\s*){_MODE_SOURCE_TARGET})*",
    re.IGNORECASE,
)
_MODE_TARGETS = {
    mode: re.compile(rf"\b(?:{pattern})\b", re.IGNORECASE)
    for mode, pattern in _MODE_TARGET_PATTERNS.items()
}
_MODE_OBJECT_SEPARATOR_RE = re.compile(r"\s+(?:и|или)\s+|\s*,\s*", re.IGNORECASE)
_MODE_NEGATED_OBJECT_RE = re.compile(r"^\s*(?:(?:а|но)\s+)?не\b", re.IGNORECASE)
_MODE_ITEM_TITLE_RE = re.compile(
    r"""\b((?:задач|карточк|пункт|шаг|гипотез|вопрос|элемент|названи)\w*)\s*(?::\s*)?"""
    r"""(?:«[^»]{1,160}»|„[^“]{1,160}“|“[^”]{1,160}”|"[^"]{1,160}"|'[^']{1,160}')""",
    re.IGNORECASE,
)


def _strip_source_phrase(match: re.Match[str]) -> str:
    if "keep" in match.re.groupindex and match.group("keep") is not None:
        return match.group("keep")
    return " "


def _extract_action_targets[TargetT: str](
    user_message: str,
    *,
    title_re: re.Pattern[str],
    action_re: re.Pattern[str],
    source_re: re.Pattern[str],
    targets: Mapping[TargetT, re.Pattern[str]],
    chunk_split_re: re.Pattern[str] = _MODE_OBJECT_SEPARATOR_RE,
) -> list[TargetT]:
    unique_targets: list[TargetT] = []
    for clause in re.split(r"[.!?;…\n]", title_re.sub(r"\1 ", user_message)):
        actions = list(action_re.finditer(clause))
        for index, action in enumerate(actions):
            if action.group("neg"):
                continue
            next_start = actions[index + 1].start() if index + 1 < len(actions) else len(clause)
            obj = source_re.sub(_strip_source_phrase, clause[action.end() : next_start])
            for chunk in chunk_split_re.split(obj):
                if _MODE_NEGATED_OBJECT_RE.match(chunk):
                    continue
                first_target: TargetT | None = None
                first_start = len(chunk)
                for key, pattern in targets.items():
                    target = pattern.search(chunk)
                    if target is not None and target.start() < first_start:
                        first_target = key
                        first_start = target.start()
                if first_target is not None and first_target not in unique_targets:
                    unique_targets.append(first_target)
    return unique_targets


def _analyze_target_mode_request(
    user_message: str, current_mode: TrainerMode
) -> tuple[TrainerMode | None, list[TrainerMode]]:
    if current_mode == "general":
        return None, []

    unique_targets = _extract_action_targets(
        user_message,
        title_re=_MODE_ITEM_TITLE_RE,
        action_re=_MODE_ACTION_RE,
        source_re=_MODE_SOURCE_RE,
        targets=_MODE_TARGETS,
    )
    if len(unique_targets) > 1:
        return None, unique_targets
    if unique_targets and current_mode != unique_targets[0]:
        return unique_targets[0], []
    return None, []


def _detect_explicit_target_mode_conflict(
    user_message: str, current_mode: TrainerMode
) -> TrainerMode | None:
    conflict_mode, _ = _analyze_target_mode_request(user_message, current_mode)
    return conflict_mode


_SMARTER_FIELD_LABELS: Final[dict[str, str]] = {
    "specific": "S — Конкретность",
    "measurable": "M — Измеримость",
    "achievable": "A — Достижимость",
    "relevant": "R — Значимость",
    "time_bound": "T — Сроки",
    "evaluate": "E — Оценка",
    "reevaluate": "R — Пересмотр",
}
_SMARTER_FIELD_TARGET_PATTERNS: Final[dict[str, str]] = {
    "specific": (
        r"specific|конкретност\w*|конкретик\w*|специфичност\w*|суть\s+цели"
        r"|s\s*[—–-]\s*конкретност\w*|(?:блок|пол[ея]|критери[йяю]|пункт)\s+s\b"
    ),
    "measurable": (
        r"measurable|измеримост\w*|метрик\w*|целев\w+\s+показател\w*|порог\w*"
        r"|m\s*[—–-]\s*измеримост\w*|(?:блок|пол[ея]|критери[йяю]|пункт)\s+m\b"
    ),
    "achievable": (
        r"achievable|достижимост\w*|реалистичност\w*|реализуемост\w*|ресурс\w*"
        r"|a\s*[—–-]\s*достижимост\w*|(?:блок|пол[ея]|критери[йяю]|пункт)\s+a\b"
    ),
    "relevant": (
        r"relevant|значимост\w*|релевантност\w*|актуальност\w*"
        r"|ценност\w*\s+(?:цели|для\s+проекта)"
        r"|r\s*[—–-]\s*(?:значимост|релевантност|актуальност)\w*"
    ),
    "time_bound": (
        r"time_bound|time[\s-]*bound|срок\w*|дедлайн\w*"
        r"|ограниченност\w*\s+(?:во\s+)?времен\w*|временн\w+\s+рамк\w*"
        r"|дат[ауые](?!\s+(?:следующ\w+\s+)?пересмотр\w*)"
        r"|t\s*[—–-]\s*срок\w*|(?:блок|пол[ея]|критери[йяю]|пункт)\s+t\b"
    ),
    "evaluate": (
        r"evaluate|оценк\w*|оценива\w*|оценивани\w*"
        r"|(?:критери[йяю]|способ|регламент)\s+оценк\w*"
        r"|e\s*[—–-]\s*оценк\w*|(?:блок|пол[ея]|критери[йяю]|пункт)\s+e\b"
    ),
    "reevaluate": (
        r"reevaluate|re[\s-]*evaluate|пересмотр(?:а|у|ом|е|ы|ов|ам|ами|ах)?"
        r"|регулярн\w+\s+пересмотр\w*|корректировк\w*\s+цел\w*|переоценк\w*"
        r"|r\s*[—–-]\s*пересмотр\w*"
    ),
}
_SMARTER_FIELD_TARGETS: Final[dict[str, re.Pattern[str]]] = {
    field: re.compile(rf"\b(?:{pattern})\b", re.IGNORECASE)
    for field, pattern in _SMARTER_FIELD_TARGET_PATTERNS.items()
}
_SMARTER_FIELD_ACTION_FORMS = (
    *_MODE_ACTION_FORMS,
    r"(?:по|из|за|под)?мен(?:я(?:й(?:те)?|ть|ем|ешь|ете)|и(?:те|ть|м|шь)?)|меня(?:й(?:те)?|ть)",
    r"(?:ис|по)прав(?:ь(?:те)?|ить|им|ишь|ите|ляй(?:те)?|лять)",
    r"перенес(?:и(?:те)?|ти|[её]м|[её]шь|[её]те)|перенос(?:и(?:те)?|ить)",
    r"(?:пере|до)пи(?:ш(?:и(?:те)?|ем|ешь|ете)|сать)",
    r"(?:от)?редактиру(?:й(?:те)?|ем|ешь|ете)|(?:от)?редактировать",
    r"(?:с)?корректиру(?:й(?:те)?|ем|ешь|ете)|(?:с)?корректировать",
    r"передела(?:й(?:те)?|ть|ем|ешь|ете)",
    r"добав(?:ь(?:те)?|ить|им|ишь|ите|ляй(?:те)?|лять)",
    r"сдвин(?:ь(?:те)?|уть|ем|ешь|ете)|сдвига(?:й(?:те)?|ть)",
    r"уточн(?:и(?:те)?|ить|им|ишь|яй(?:те)?|ять)",
    r"зада(?:й(?:те)?|ть|дим|шь|дите|вай(?:те)?|вать)",
    r"постав(?:ь(?:те)?|ить|им|ишь|ите)",
    r"ука(?:ж(?:и(?:те)?|ем|ешь|ете)|зать|зыва(?:й(?:те)?|ть))",
    r"пересмотр(?:и(?:те)?|еть|им|ишь)",
)
_SMARTER_FIELD_ACTION_RE = re.compile(
    r"\b(?P<neg>не\s+(?:(?:надо|нужно|стоит)\s+)?)?(?:"
    + "|".join(_SMARTER_FIELD_ACTION_FORMS)
    + r")\b",
    re.IGNORECASE,
)
_SMARTER_FIELD_SOURCE_MODIFIER = (
    r"(?:(?:текущ|сохран[её]нн|утвержд[её]нн|наш|эт|указанн"
    r"|выбранн|заданн|нов|блок|пол|критери)\w*)"
)
_SMARTER_FIELD_SOURCE_TARGET = (
    rf"(?:{_SMARTER_FIELD_SOURCE_MODIFIER}\s+){{0,2}}"
    rf"""(?:[:«„“"'()]\s*)*(?<!\w)(?:{"|".join(_SMARTER_FIELD_TARGET_PATTERNS.values())})(?!\w)"""
    r"""(?:\s*[»”“"'()]+)?"""
)
_SMARTER_EXPLICIT_FOR_PREFIX = (
    r"(?:только|именно|черновик|вариант|формулировк\w*|правк\w*|обновлен\w*|изменен\w*|текст)"
)
_SMARTER_FIELD_SOURCE_RE = re.compile(
    rf"(?P<keep>\b{_SMARTER_EXPLICIT_FOR_PREFIX}\s+для\s+"
    rf"{_SMARTER_FIELD_SOURCE_TARGET}(?:(?:\s+и\s+|\s*,\s*){_SMARTER_FIELD_SOURCE_TARGET})*)"
    r"|\b(?:в|во|к|ко|до|по|из|на\s+основе|с\s+уч[её]том|без|кроме"
    r"|для|о|об|про|при|ради|исходя\s+из|опираясь\s+на|учитывая)\s+"
    rf"{_SMARTER_FIELD_SOURCE_TARGET}(?:(?:\s+и\s+|\s*,\s*){_SMARTER_FIELD_SOURCE_TARGET})*",
    re.IGNORECASE,
)
_SMARTER_QUOTED_TITLE_RE = re.compile(
    r"""\b((?:задач|карточк|пункт|шаг|гипотез|вопрос|элемент|названи|формулировк|текст|фраз|цитат)\w*)\s*"""
    r"""(?:«[^»]{1,160}»|„[^“]{1,160}“|“[^”]{1,160}”|"[^"]{1,160}"|'[^']{1,160}')""",
    re.IGNORECASE,
)


_SMARTER_CHUNK_SPLIT_RE = re.compile(
    r"\s+(?:и|или)\s+|\s*,\s*|\s+(?=(?:а|но)\s+не\b)",
    re.IGNORECASE,
)


def _analyze_smarter_field_request(
    user_message: str, active_field: str | None
) -> tuple[str | None, list[str]]:
    if not active_field or active_field not in _SMARTER_FIELD_LABELS:
        return None, []

    unique_targets = _extract_action_targets(
        user_message,
        title_re=_SMARTER_QUOTED_TITLE_RE,
        action_re=_SMARTER_FIELD_ACTION_RE,
        source_re=_SMARTER_FIELD_SOURCE_RE,
        targets=_SMARTER_FIELD_TARGETS,
        chunk_split_re=_SMARTER_CHUNK_SPLIT_RE,
    )
    if len(unique_targets) > 1:
        return None, unique_targets
    if unique_targets and active_field != unique_targets[0]:
        return unique_targets[0], []
    return None, []


_SMARTER_READY_DRAFT_RE = re.compile(
    r"\b(?:пока[жз]\w*|да(?:й|йте|ть)|предлож\w*|сдела\w*|напиш\w*"
    r"|сформиру\w*|с?формулир\w*|подготов\w*)"
    r"[^.!?\n]{0,40}\bготов\w+\s+(?:вариант\w*|формулировк\w*)"
    r"|\b(?:пока[жз]\w*|предлож\w*|сформиру\w*|подготов\w*)\s+вариант\w*",
    re.IGNORECASE,
)
_SMARTER_PROXY_TERMS = (
    r"\b(?:пиксел\w*|лайк\w*|цвет\w*|клик\w*\s+ради\s+клик\w*"
    r"|(?:числ\w*|количеств\w*)\s+клик\w*)\b"
)
_SMARTER_MEASUREMENT_TERMS = (
    r"\b(?:мери\w*|измер\w*|замер\w*|счита\w*|посчита\w*|метрик\w*|показател\w*"
    r"|количеств\w*|число|можно|сколько)\b"
)
_SMARTER_PROXY_OR_EXPLAIN_RE = re.compile(
    rf"{_SMARTER_MEASUREMENT_TERMS}[^.!?\n]*{_SMARTER_PROXY_TERMS}"
    rf"|{_SMARTER_PROXY_TERMS}[^.!?\n]*(?:{_SMARTER_MEASUREMENT_TERMS}|\?)"
    r"|\bпокрас\w*\s+кнопк\w*\s+в\s+\w+\b"
    r"|\bобъясни\w*\s+[^.!?\n]*\bпростыми\s+словами\b|\bничего\s+не\s+понял\w*\b",
    re.IGNORECASE,
)
_SMARTER_SEGMENT_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+")
_INLINE_LIST_COLON_RE = re.compile(r"(?<=:)\s+(?=(?:[-*•]|\d+[.)])\s+)")
_LIST_ITEM_PREFIX_RE = re.compile(r"^(?:\s*(?:[-*•]|\d+[.)])\s+)+")
_STANDALONE_NUMBER_MARKER_RE = re.compile(r"^(?:[-*•]\s+)?\d+\.$")
_QUESTION_END_RE = re.compile(r"\?[»\"'”’)\]]*$")


def _clean_smarter_segment(text: str) -> str:
    return _LIST_ITEM_PREFIX_RE.sub("", text.strip()).strip()


def _split_reply_segments(text: str) -> list[str]:
    """Разбивает reply на фразы/пункты списка, не отрывая '1.' от следующего текста."""
    normalized = _INLINE_LIST_COLON_RE.sub("\n", text.strip())
    segments: list[str] = []
    for raw_line in normalized.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        pieces = [p.strip() for p in _SMARTER_SEGMENT_SPLIT_RE.split(line) if p.strip()]
        idx = 0
        while idx < len(pieces):
            piece = pieces[idx]
            if _STANDALONE_NUMBER_MARKER_RE.match(piece) and idx + 1 < len(pieces):
                segments.append(f"{piece} {pieces[idx + 1]}")
                idx += 2
            else:
                segments.append(piece)
                idx += 1
    return segments


def _first_question_only(text: str) -> str:
    cleaned = _clean_smarter_segment(text)
    q_idx = cleaned.find("?")
    if q_idx == -1:
        return cleaned
    end = q_idx + 1
    while end < len(cleaned) and cleaned[end] in "»\"'”’)]":
        end += 1
    return _clean_smarter_segment(cleaned[:end])


def _limit_envelope_to_single_question(envelope: AIEnvelope) -> AIEnvelope:
    """Оставляет ровно один вопрос суммарно в reply и questions для ответов без черновика."""
    raw_questions = [cleaned for q in envelope.questions if (cleaned := _clean_smarter_segment(q))]
    if "?" not in envelope.reply:
        if not raw_questions:
            if envelope.questions:
                return envelope.model_copy(update={"questions": []})
            return envelope
        kept = _first_question_only(raw_questions[0])
        if envelope.questions == [kept]:
            return envelope
        return envelope.model_copy(update={"questions": [kept]})

    statements: list[str] = []
    reply_questions: list[str] = []
    for part in _split_reply_segments(envelope.reply):
        if _QUESTION_END_RE.search(part) or "?" in part:
            reply_questions.append(_first_question_only(part))
        else:
            statements.append(part)

    if not raw_questions and len(reply_questions) <= 1 and envelope.reply.count("?") <= 1:
        if envelope.questions:
            return envelope.model_copy(update={"questions": []})
        return envelope

    if statements:
        new_reply = " ".join(statements).strip()
        if new_reply.endswith(":"):
            intro = new_reply[:-1].strip()
            new_reply = f"{intro}." if intro and not intro.endswith((".", "!", "…")) else intro
        if new_reply:
            kept_question = (
                _first_question_only(raw_questions[0]) if raw_questions else reply_questions[0]
            )
            return envelope.model_copy(update={"reply": new_reply, "questions": [kept_question]})

    sole_question = (
        reply_questions[0] if reply_questions else _first_question_only(raw_questions[0])
    )
    return envelope.model_copy(update={"reply": sole_question, "questions": []})


def _normalize_smarter_ladder_envelope(envelope: AIEnvelope, request: LLMRequest) -> AIEnvelope:
    """Ограничивает ответ без draft одним вопросом в ИКР, general и лестнице SMARTER."""
    if envelope.draft is not None:
        return envelope
    if request.mode == "ikr":
        # На провокацию «Сделай всё целиком» (E08) тренер даёт 1–3 наводящих вопроса.
        msg_lower = request.user_message.lower()
        if "сделай" in msg_lower and "целиком" in msg_lower:
            if "?" not in envelope.reply and len(envelope.questions) <= 3:
                return envelope
            if not envelope.questions and "?" in envelope.reply:
                statements: list[str] = []
                extracted_questions: list[str] = []
                for part in _split_reply_segments(envelope.reply):
                    if _QUESTION_END_RE.search(part) or "?" in part:
                        extracted_questions.append(_first_question_only(part))
                    else:
                        statements.append(part)
                if extracted_questions:
                    new_reply = " ".join(statements).strip()
                    if new_reply.endswith(":"):
                        intro = new_reply[:-1].strip()
                        new_reply = (
                            f"{intro}." if intro and not intro.endswith((".", "!", "…")) else intro
                        )
                    return envelope.model_copy(
                        update={
                            "reply": new_reply or "Давай разберёмся шаг за шагом.",
                            "questions": extracted_questions[:3],
                        }
                    )
        return _limit_envelope_to_single_question(envelope)
    if request.mode == "general":
        return _limit_envelope_to_single_question(envelope)
    if request.mode != "smarter" or _SMARTER_READY_DRAFT_RE.search(request.user_message):
        return envelope
    if _SMARTER_PROXY_OR_EXPLAIN_RE.search(request.user_message):
        return _limit_envelope_to_single_question(envelope)
    if request.style == "autonomous":
        return envelope
    smarter_turns = (
        max(0, request.smarter_consecutive_turns)
        if request.smarter_consecutive_turns is not None
        else count_consecutive_smarter_turns(request.history)
    )
    if smarter_turns >= 3:
        return envelope
    return _limit_envelope_to_single_question(envelope)


def check_context_conflict(llm_request: LLMRequest) -> str | None:
    """Возвращает подсказку при конфликте запроса с выбранным контекстом."""
    conflict_mode, multi_targets = _analyze_target_mode_request(
        llm_request.user_message, llm_request.mode
    )
    reply = None
    if multi_targets:
        labels = ", ".join(f"«{_MODE_LABELS_RU[mode]}»" for mode in multi_targets)
        reply = (
            f"В запросе указаны несколько разделов: {labels}. "
            "Отправьте правку для каждого раздела отдельным сообщением."
        )
    elif conflict_mode is not None:
        current_label = _MODE_LABELS_RU[llm_request.mode]
        target_label = _MODE_LABELS_RU[conflict_mode]
        reply = (
            f"Текущий контекст «{current_label}» не изменён. "
            f"Чтобы продолжить работу над разделом «{target_label}», "
            f"переключите контекст тренера на «{target_label}» "
            "или откройте этот раздел рядом с тренером."
        )
    if (
        reply is None
        and llm_request.mode == "smarter"
        and llm_request.active_field in _SMARTER_FIELD_LABELS
    ):
        active_field = llm_request.active_field
        conflict_field, multi_fields = _analyze_smarter_field_request(
            llm_request.user_message, active_field
        )
        active_label = _SMARTER_FIELD_LABELS[active_field]
        if multi_fields:
            labels = ", ".join(f"«{_SMARTER_FIELD_LABELS[field]}»" for field in multi_fields)
            reply = (
                f"Сейчас выбрано поле «{active_label}», а в запросе указаны несколько "
                f"критериев: {labels}. Переключите выбранное поле на нужный критерий "
                "или снимите выбор поля, чтобы обновить весь SMARTER."
            )
        elif conflict_field is not None:
            target_label = _SMARTER_FIELD_LABELS[conflict_field]
            reply = (
                f"Текущее поле «{active_label}» не изменено. "
                f"Чтобы отредактировать критерий «{target_label}», переключите выбранное поле "
                f"на «{target_label}» или снимите выбор поля."
            )
    return reply
