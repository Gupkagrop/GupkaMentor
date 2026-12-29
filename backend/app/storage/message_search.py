"""Подстрочный поиск в переписке через SQLite FTS5."""

from typing import Literal

from sqlalchemy import Connection, TextClause, text

MessageTable = Literal["chat_messages", "messages"]
MESSAGE_TABLES: tuple[MessageTable, ...] = ("chat_messages", "messages")


def is_message_search_table(name: str | None) -> bool:
    suffixes = ("keys", "fts", "fts_data", "fts_idx", "fts_docsize", "fts_config")
    return any(
        name == f"{table}_search_{suffix}" for table in MESSAGE_TABLES for suffix in suffixes
    )


def ensure_message_search(conn: Connection, table: MessageTable) -> None:
    keys, index = f"{table}_search_keys", f"{table}_search_fts"
    if conn.execute(text("SELECT 1 FROM sqlite_master WHERE name=:name"), {"name": index}).first():
        return
    conn.exec_driver_sql(
        f"CREATE TABLE {keys}(rowid INTEGER PRIMARY KEY, message_id TEXT UNIQUE NOT NULL)"
    )
    conn.exec_driver_sql(
        f"CREATE VIRTUAL TABLE {index} USING fts5("
        "body, content='', tokenize='trigram case_sensitive 1')"
    )
    conn.exec_driver_sql(f"INSERT INTO {keys}(message_id) SELECT id FROM {table}")
    conn.exec_driver_sql(
        f"INSERT INTO {index}(rowid, body) SELECT k.rowid, unicode_casefold(m.content) "
        f"FROM {table} m JOIN {keys} k ON k.message_id=m.id"
    )
    insert = (
        f"INSERT INTO {keys}(message_id) VALUES(NEW.id); "
        f"INSERT INTO {index}(rowid, body) SELECT rowid, unicode_casefold(NEW.content) "
        f"FROM {keys} WHERE message_id=NEW.id;"
    )
    delete = (
        f"INSERT INTO {index}({index}, rowid, body) "
        f"SELECT 'delete', rowid, unicode_casefold(OLD.content) "
        f"FROM {keys} WHERE message_id=OLD.id; "
        f"DELETE FROM {keys} WHERE message_id=OLD.id;"
    )
    for action, statements in (
        ("INSERT", insert),
        ("DELETE", delete),
        ("UPDATE OF content, id", delete + insert),
    ):
        trigger = f"{table}_search_{action.split()[0].lower()}"
        conn.exec_driver_sql(
            f"CREATE TRIGGER {trigger} AFTER {action} ON {table} BEGIN {statements} END"
        )


def drop_message_search(conn: Connection, table: MessageTable) -> None:
    for action in ("insert", "update", "delete"):
        conn.exec_driver_sql(f"DROP TRIGGER {table}_search_{action}")
    conn.exec_driver_sql(f"DROP TABLE {table}_search_fts")
    conn.exec_driver_sql(f"DROP TABLE {table}_search_keys")


def message_candidates(table: MessageTable, needle: str) -> TextClause:
    index = f"{table}_search_fts"
    return text(
        f"SELECT k.message_id FROM {index} JOIN {table}_search_keys k "
        f"ON k.rowid={index}.rowid WHERE {index} MATCH :message_phrase"
    ).bindparams(message_phrase='"' + needle.replace('"', '""') + '"')
