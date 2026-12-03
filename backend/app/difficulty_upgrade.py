"""Convert difficulty identifiers in existing databases before serving them."""
from sqlite3 import Connection
from typing import Literal

from .difficulty import EASY, STANDARD

_RENAMED = ((EASY, "beginner"), (STANDARD, "intermediate"), (STANDARD, "advanced"))


def migrate_difficulties(con: Connection, table: Literal["rooms", "races", "runs"]) -> None:
    con.executemany(f"UPDATE {table} SET level = ? WHERE level = ?", _RENAMED)
