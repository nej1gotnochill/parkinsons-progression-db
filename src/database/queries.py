"""Parser and runner for the numbered query library in sql/08_research_queries.sql."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from src.config import SQL_DIR
from src.database.connection import get_connection

QUERY_LIBRARY = SQL_DIR / "08_research_queries.sql"
MARKER = re.compile(r"^-- QUERY (\d+):[ \t]*(.+)$", re.MULTILINE)


@dataclass
class SqlQuery:
    number: int
    title: str
    sql: str


def parse_queries(text: str) -> list[SqlQuery]:
    """Split a SQL file into its ``-- QUERY n: title`` sections."""
    matches = list(MARKER.finditer(text))
    queries: list[SqlQuery] = []
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        # Drop leading comment lines that document the query.
        lines = [line for line in body.splitlines() if not line.strip().startswith("--")]
        sql = "\n".join(lines).strip()
        if sql:
            queries.append(SqlQuery(int(match.group(1)), match.group(2).strip(), sql))
    return queries


def load_queries(path: Path | None = None) -> list[SqlQuery]:
    return parse_queries((path or QUERY_LIBRARY).read_text(encoding="utf-8"))


def run_queries(max_rows: int = 5) -> list[dict]:
    """Execute every query; report status and how many rows were fetched."""
    results = []
    with get_connection() as conn:
        for query in load_queries():
            sql = query.sql.rstrip().rstrip(";")
            try:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    rows = cur.fetchmany(max_rows)
                    columns = [d[0] for d in cur.description] if cur.description else []
                results.append(
                    {
                        "number": query.number,
                        "title": query.title,
                        "ok": True,
                        "rows_preview": len(rows),
                        "columns": columns,
                    }
                )
            except Exception as exc:  # pragma: no cover - surfaced to the caller
                conn.rollback()
                results.append(
                    {
                        "number": query.number,
                        "title": query.title,
                        "ok": False,
                        "error": str(exc).strip(),
                    }
                )
        conn.rollback()
    return results
