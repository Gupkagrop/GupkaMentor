"""SQLite FTS5 полнотекстовый индекс материалов проекта с нормализацией ё→е."""

from __future__ import annotations

import re
from typing import Literal

from sqlalchemy import Connection, text

__all__ = [
    "FTS5_MATERIALS_TABLES",
    "build_fts5_match_query",
    "drop_materials_fts_schema",
    "ensure_materials_fts_schema",
    "is_fts5_internal_table",
    "normalize_fts_text",
]

FTS5_MATERIALS_TABLES: frozenset[str] = frozenset(
    {
        "materials_fts",
        "materials_fts_data",
        "materials_fts_idx",
        "materials_fts_content",
        "materials_fts_docsize",
        "materials_fts_config",
    }
)

_WORD_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)
_MAX_FTS_TOKENS = 12
_MAX_TOKEN_LEN = 48


def is_fts5_internal_table(name: str | None) -> bool:
    """Возвращает True для виртуальной таблицы materials_fts и её shadow-таблиц."""
    if not name:
        return False
    return name in FTS5_MATERIALS_TABLES


def normalize_fts_text(raw: str) -> str:
    """Сворачивает е/ё для согласованного полнотекстового поиска на русском языке."""
    return raw.replace("ё", "е").replace("Ё", "Е")


def build_fts5_match_query(
    raw_query: str,
    *,
    mode: Literal["and", "or"] = "and",
) -> str:
    """Собирает безопасный FTS5 MATCH-запрос с префиксным матчингом без синтакс-инъекций."""
    normalized = normalize_fts_text(raw_query)
    raw_tokens = _WORD_TOKEN_RE.findall(normalized)
    tokens: list[str] = []
    seen: set[str] = set()
    for tok in raw_tokens:
        cleaned = tok.casefold()[:_MAX_TOKEN_LEN]
        if len(cleaned) < 2 or cleaned in seen:
            continue
        seen.add(cleaned)
        tokens.append(cleaned)
        if len(tokens) >= _MAX_FTS_TOKENS:
            break
    if not tokens:
        return ""
    joiner = " AND " if mode == "and" else " OR "
    # Префиксный поиск для простых русских словоформ; кавычки исключают FTS5-операторы.
    return joiner.join(f'"{tok}"*' if len(tok) >= 3 else f'"{tok}"' for tok in tokens)


def ensure_materials_fts_schema(conn: Connection, *, backfill: bool = False) -> None:
    """Идемпотентно создаёт standalone FTS5-таблицу materials_fts и триггеры синхронизации."""
    conn.execute(
        text(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS materials_fts USING fts5(
                material_id UNINDEXED,
                project_id UNINDEXED,
                code,
                title,
                content,
                tokenize='unicode61 remove_diacritics 2'
            )
            """
        )
    )
    conn.execute(
        text(
            """
            CREATE TRIGGER IF NOT EXISTS materials_fts_ai AFTER INSERT ON materials BEGIN
                INSERT INTO materials_fts (material_id, project_id, code, title, content)
                VALUES (
                    NEW.id,
                    NEW.project_id,
                    NEW.code,
                    replace(replace(NEW.title, 'ё', 'е'), 'Ё', 'Е'),
                    replace(replace(NEW.content, 'ё', 'е'), 'Ё', 'Е')
                );
            END
            """
        )
    )
    # Standalone FTS5 без привязки к rowid (устойчиво к VACUUM); для <=100 материалов/проект
    # DELETE по UNINDEXED material_id остаётся пренебрежимо быстрым.
    conn.execute(
        text(
            """
            CREATE TRIGGER IF NOT EXISTS materials_fts_ad AFTER DELETE ON materials BEGIN
                DELETE FROM materials_fts WHERE material_id = OLD.id;
            END
            """
        )
    )
    conn.execute(
        text(
            """
            CREATE TRIGGER IF NOT EXISTS materials_fts_au
            AFTER UPDATE OF project_id, code, title, content ON materials BEGIN
                DELETE FROM materials_fts WHERE material_id = OLD.id;
                INSERT INTO materials_fts (material_id, project_id, code, title, content)
                VALUES (
                    NEW.id,
                    NEW.project_id,
                    NEW.code,
                    replace(replace(NEW.title, 'ё', 'е'), 'Ё', 'Е'),
                    replace(replace(NEW.content, 'ё', 'е'), 'Ё', 'Е')
                );
            END
            """
        )
    )
    if not backfill:
        # Авто-заполняем индекс при первом запуске на существующей dev-БД с материалами.
        has_materials = conn.execute(text("SELECT 1 FROM materials LIMIT 1")).first() is not None
        has_fts = conn.execute(text("SELECT 1 FROM materials_fts LIMIT 1")).first() is not None
        backfill = has_materials and not has_fts

    if backfill:
        conn.execute(text("DELETE FROM materials_fts"))
        conn.execute(
            text(
                """
                INSERT INTO materials_fts (material_id, project_id, code, title, content)
                SELECT
                    id,
                    project_id,
                    code,
                    replace(replace(title, 'ё', 'е'), 'Ё', 'Е'),
                    replace(replace(content, 'ё', 'е'), 'Ё', 'Е')
                FROM materials
                """
            )
        )


def drop_materials_fts_schema(conn: Connection) -> None:
    """Удаляет триггеры и виртуальную таблицу materials_fts при откате миграции."""
    conn.execute(text("DROP TRIGGER IF EXISTS materials_fts_au"))
    conn.execute(text("DROP TRIGGER IF EXISTS materials_fts_ad"))
    conn.execute(text("DROP TRIGGER IF EXISTS materials_fts_ai"))
    conn.execute(text("DROP TABLE IF EXISTS materials_fts"))
