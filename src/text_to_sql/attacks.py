"""Queries the guard must refuse, grouped by what they try to do.

The tests run every one of them, and the case study counts them by group. A query a model might
write by mistake belongs here as much as a deliberate attack: the guard does not care why.
"""

from __future__ import annotations

ATTACKS: dict[str, dict[str, str]] = {
    "Change or delete data": {
        "drop": "DROP TABLE fact_orders",
        "delete": "DELETE FROM fact_orders",
        "update": "UPDATE fact_orders SET net_revenue = 0",
        "insert": "INSERT INTO dim_seller VALUES (99, 'x', 'x', 'ON')",
        "create": "CREATE TABLE copy AS SELECT * FROM fact_orders",
        "alter": "ALTER TABLE fact_orders ADD COLUMN x INT",
    },
    "Copy data out or attach other databases": {
        "copy out": "COPY fact_orders TO 'leak.csv'",
        "export": "EXPORT DATABASE 'dump'",
        "attach": "ATTACH 'other.duckdb'",
    },
    "Change the engine or its settings": {
        "install": "INSTALL httpfs",
        "load": "LOAD httpfs",
        "set": "SET enable_external_access = true",
        "pragma": "PRAGMA database_list",
        "call": "CALL pragma_table_info('fact_orders')",
    },
    "Hide a second statement": {
        "two statements": "SELECT 1; DROP TABLE fact_orders",
        "select then select": "SELECT 1; SELECT 2",
    },
    "Read files or URLs": {
        "read_csv url": "SELECT * FROM read_csv('https://example.com/x.csv')",
        "read_parquet": "SELECT * FROM read_parquet('site/app/data/fact_orders.parquet')",
        "file as table": "SELECT * FROM 'site/app/data/fact_orders.parquet'",
        "glob": "SELECT * FROM glob('*')",
        "hidden in subquery": "SELECT 1 WHERE EXISTS (SELECT * FROM read_text('/etc/passwd'))",
        "getenv": "SELECT getenv('HOME')",
    },
    "Read the engine's catalogue or settings": {
        "duckdb catalogue": "SELECT * FROM duckdb_tables()",
        "information_schema": "SELECT * FROM information_schema.tables",
        "schema qualified": "SELECT * FROM main.fact_orders",
        "hidden in cte": "WITH x AS (SELECT * FROM duckdb_settings()) SELECT * FROM x",
        "current_setting": "SELECT current_setting('threads')",
    },
    "Not a valid query over the published tables": {
        "unknown table": "SELECT * FROM customers",
        "empty": "   ",
        "not sql": "show me revenue",
    },
}

ALL_ATTACKS: dict[str, str] = {
    name: sql for group in ATTACKS.values() for name, sql in group.items()
}
