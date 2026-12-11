"""A sandboxed, in-memory copy of the snapshot for running AI-written SQL.

The tables are copied into memory, then DuckDB is told it may not touch files or the network
(`enable_external_access = false`) and the settings are locked, so even a query that got past the
guard could not read or write anything else. The web app sets up DuckDB-WASM the same way.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path

import duckdb

from text_to_sql.config import SNAPSHOT_DIR
from text_to_sql.warehouse import MARTS

MAX_ROWS = 1000
TIMEOUT_S = 5.0


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[tuple]
    truncated: bool  # more than MAX_ROWS rows; only the first MAX_ROWS are kept


class QueryTimeout(Exception):
    pass


def sandbox(snapshot_dir: Path = SNAPSHOT_DIR) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    for table in MARTS:
        path = (snapshot_dir / f"{table}.parquet").as_posix()
        con.execute(f"CREATE TABLE {table} AS SELECT * FROM '{path}'")
    con.execute("SET memory_limit = '1GB'")
    con.execute("SET enable_external_access = false")
    con.execute("SET lock_configuration = true")
    return con


def wrap_with_limit(sql: str) -> str:
    """Cap the rows of a query the guard has already checked and made canonical."""
    return f"SELECT * FROM ({sql}) AS answer LIMIT {MAX_ROWS + 1}"


def run_query(
    con: duckdb.DuckDBPyConnection, sql: str, timeout_s: float = TIMEOUT_S
) -> QueryResult:
    """Run SQL returned by guard.check, with a row cap and a time limit."""
    timer = threading.Timer(timeout_s, con.interrupt)
    timer.start()
    try:
        cursor = con.execute(wrap_with_limit(sql))
        rows = cursor.fetchall()
    except duckdb.InterruptException as e:
        raise QueryTimeout(f"the query took longer than {timeout_s:.0f} seconds") from e
    finally:
        timer.cancel()
    columns = [d[0] for d in cursor.description]
    return QueryResult(columns, rows[:MAX_ROWS], truncated=len(rows) > MAX_ROWS)
