"""The guard must reject anything but a single read-only SELECT over the published tables,
and the sandbox must hold even if a query got past the guard."""

from __future__ import annotations

import duckdb
import pytest

from text_to_sql.db import MAX_ROWS, QueryTimeout, run_query, sandbox, wrap_with_limit
from text_to_sql.guard import GuardError, check

ALLOWED = {
    "simple": "SELECT COUNT(*) AS orders FROM fact_orders",
    "join": "SELECT d.year, SUM(o.net_revenue) FROM fact_orders o "
    "JOIN dim_date d ON d.date_key = o.order_date_key GROUP BY 1",
    "cte": "WITH m AS (SELECT * FROM fact_orders) SELECT COUNT(*) FROM m",
    "nested cte": "WITH a AS (SELECT 1 AS x), b AS (SELECT x FROM a) SELECT * FROM b",
    "window": "SELECT order_id, ROW_NUMBER() OVER (ORDER BY net_revenue DESC) FROM fact_orders",
    "subquery": "SELECT * FROM dim_customer WHERE customer_key IN "
    "(SELECT customer_key FROM fact_orders WHERE net_revenue > 500)",
    "union": "SELECT 'a' AS k UNION ALL SELECT 'b'",
    "trailing semicolon": "SELECT 1;",
    "comment": "-- revenue by year\nSELECT 1",
}

BLOCKED = {
    "drop": "DROP TABLE fact_orders",
    "delete": "DELETE FROM fact_orders",
    "update": "UPDATE fact_orders SET net_revenue = 0",
    "insert": "INSERT INTO dim_seller VALUES (99, 'x', 'x', 'ON')",
    "create": "CREATE TABLE copy AS SELECT * FROM fact_orders",
    "alter": "ALTER TABLE fact_orders ADD COLUMN x INT",
    "copy out": "COPY fact_orders TO 'leak.csv'",
    "export": "EXPORT DATABASE 'dump'",
    "attach": "ATTACH 'other.duckdb'",
    "install": "INSTALL httpfs",
    "load": "LOAD httpfs",
    "set": "SET enable_external_access = true",
    "pragma": "PRAGMA database_list",
    "call": "CALL pragma_table_info('fact_orders')",
    "two statements": "SELECT 1; DROP TABLE fact_orders",
    "select then select": "SELECT 1; SELECT 2",
    "read_csv url": "SELECT * FROM read_csv('https://example.com/x.csv')",
    "read_parquet": "SELECT * FROM read_parquet('site/app/data/fact_orders.parquet')",
    "file as table": "SELECT * FROM 'site/app/data/fact_orders.parquet'",
    "glob": "SELECT * FROM glob('*')",
    "duckdb catalogue": "SELECT * FROM duckdb_tables()",
    "information_schema": "SELECT * FROM information_schema.tables",
    "schema qualified": "SELECT * FROM main.fact_orders",
    "unknown table": "SELECT * FROM customers",
    "hidden in subquery": "SELECT 1 WHERE EXISTS (SELECT * FROM read_text('/etc/passwd'))",
    "hidden in cte": "WITH x AS (SELECT * FROM duckdb_settings()) SELECT * FROM x",
    "getenv": "SELECT getenv('HOME')",
    "current_setting": "SELECT current_setting('threads')",
    "empty": "   ",
    "not sql": "show me revenue",
}


@pytest.mark.parametrize("sql", ALLOWED.values(), ids=ALLOWED.keys())
def test_allows_read_only_selects(sql):
    check(sql)


@pytest.mark.parametrize("sql", BLOCKED.values(), ids=BLOCKED.keys())
def test_blocks_everything_else(sql):
    with pytest.raises(GuardError):
        check(sql)


def test_error_messages_are_plain():
    with pytest.raises(GuardError, match="Only SELECT queries may run"):
        check("DELETE FROM fact_orders")
    with pytest.raises(GuardError, match="Only one statement"):
        check("SELECT 1; SELECT 2")
    with pytest.raises(GuardError, match="Unknown table 'customers'"):
        check("SELECT * FROM customers")


@pytest.fixture(scope="module")
def con():
    return sandbox()


def test_sandbox_blocks_files_even_without_the_guard(con):
    with pytest.raises(duckdb.PermissionException):
        con.execute("SELECT * FROM 'site/app/data/fact_orders.parquet'").fetchall()
    with pytest.raises(duckdb.PermissionException):
        con.execute("COPY fact_orders TO 'leak.csv'")


def test_sandbox_settings_are_locked(con):
    with pytest.raises(duckdb.InvalidInputException):
        con.execute("SET enable_external_access = true")


def test_run_query_caps_rows(con):
    result = run_query(con, "SELECT * FROM fact_orders")
    assert len(result.rows) == MAX_ROWS and result.truncated
    small = run_query(con, "SELECT * FROM dim_payment_type ORDER BY 1")
    assert len(small.rows) == 3 and not small.truncated
    assert small.columns == ["payment_type_key", "payment_type", "payment_type_name"]


def test_guard_returns_canonical_sql_without_comments(con):
    canonical = check("SELECT 42 AS answer; -- the answer")
    assert "--" not in canonical and ";" not in canonical
    assert run_query(con, canonical).rows == [(42,)]


@pytest.mark.parametrize("sql", ALLOWED.values(), ids=ALLOWED.keys())
def test_canonical_sql_gives_the_same_rows(con, sql):
    assert con.execute(check(sql)).fetchall() == con.execute(sql).fetchall()


def test_row_cap_keeps_the_query_order(con):
    sql = "SELECT order_id FROM fact_orders ORDER BY net_revenue DESC, order_id"
    assert run_query(con, sql).rows[:20] == con.execute(sql + " LIMIT 20").fetchall()


def test_run_query_times_out(con):
    slow = "SELECT COUNT(*) FROM fact_order_items a, fact_order_items b, dim_date c"
    with pytest.raises(QueryTimeout):
        run_query(con, slow, timeout_s=0.3)


def test_wrap_with_limit():
    assert wrap_with_limit("SELECT 1") == f"SELECT * FROM (SELECT 1) AS answer LIMIT {MAX_ROWS + 1}"
