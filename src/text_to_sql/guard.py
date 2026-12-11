"""The SQL guard: only one read-only SELECT over the published tables may run.

DuckDB's own parser does the work (`json_serialize_sql`), so the guard sees exactly what the
engine would run, not a regular expression's guess. The guard returns the query rebuilt from the
checked syntax tree (`json_deserialize_sql`), and that canonical text is what runs: comments,
stray semicolons and other tricks cannot change it after the check. The web app runs the same
checks in the browser with DuckDB-WASM (site/app/guard.js), from the rules in assistant.json.
"""

from __future__ import annotations

import json
from collections.abc import Iterator

import duckdb

from text_to_sql.warehouse import MARTS

ALLOWED_TABLES = frozenset(MARTS)
# Functions that read files, URLs or the engine's own catalogue. The sandbox blocks file and
# network access anyway; refusing them here gives a clear message instead of a runtime error.
BLOCKED_FUNCTION_PREFIXES = (
    "read_", "glob", "sniff_csv", "parquet_", "duckdb_", "pragma_", "query", "getenv",
    "current_setting", "iceberg_", "delta_", "sql_auto_complete", "which_secret",
)  # fmt: skip


class GuardError(ValueError):
    """The SQL is not allowed to run. The message says why, in plain words."""


def _nodes(tree: object) -> Iterator[dict]:
    if isinstance(tree, dict):
        yield tree
        for value in tree.values():
            yield from _nodes(value)
    elif isinstance(tree, list):
        for item in tree:
            yield from _nodes(item)


def check(sql: str, parser: duckdb.DuckDBPyConnection | None = None) -> str:
    """Return the canonical SQL to run, or raise GuardError.

    Only a single SELECT that reads the published tables passes.
    """
    if not sql or not sql.strip():
        raise GuardError("The query is empty.")
    con = parser or duckdb.connect()
    serialized = con.execute("SELECT json_serialize_sql(?)", [sql]).fetchone()[0]
    parsed = json.loads(serialized)
    if parsed.get("error"):
        message = parsed.get("error_message", "")
        if "Only SELECT statements" in message:
            raise GuardError("Only SELECT queries may run; this statement would change something.")
        raise GuardError(f"The query is not valid SQL: {message}")
    statements = parsed["statements"]
    if len(statements) != 1:
        raise GuardError("Only one statement may run at a time.")

    nodes = list(_nodes(statements[0]))
    cte_names = {
        entry["key"].lower()
        for node in nodes
        if isinstance(node.get("cte_map"), dict)
        for entry in node["cte_map"].get("map", [])
    }
    for node in nodes:
        kind = node.get("type")
        if kind == "TABLE_FUNCTION":
            name = node.get("function", {}).get("function_name", "a table function")
            raise GuardError(f"Table functions such as {name}() are not allowed.")
        if kind == "BASE_TABLE":
            table = node.get("table_name", "").lower()
            if node.get("schema_name") or node.get("catalog_name"):
                raise GuardError(f"Only the published tables may be read, not {table}.")
            if table not in ALLOWED_TABLES and table not in cte_names:
                raise GuardError(f"Unknown table {table!r}. Only the published tables may be read.")
        if node.get("class") == "FUNCTION":
            name = node.get("function_name", "").lower()
            if name.startswith(BLOCKED_FUNCTION_PREFIXES):
                raise GuardError(f"The function {name}() is not allowed.")
    return con.execute("SELECT json_deserialize_sql(?::JSON)", [serialized]).fetchone()[0]
