"""Data-quality checks on the warehouse build and the committed Parquet snapshot."""

from __future__ import annotations

import duckdb
import pytest

from text_to_sql.config import SNAPSHOT_DIR
from text_to_sql.warehouse import MARTS, build

KEYS = {
    "dim_date": ["date_key"],
    "dim_product_category": ["category_key"],
    "dim_seller": ["seller_key"],
    "dim_product": ["product_key"],
    "dim_payment_type": ["payment_type_key"],
    "dim_customer": ["customer_key"],
    "fact_orders": ["order_id"],
    "fact_order_items": ["order_id", "line_no"],
}
REFERENCES = [  # (table, column, parent table, parent key)
    ("fact_orders", "customer_key", "dim_customer", "customer_key"),
    ("fact_orders", "order_date_key", "dim_date", "date_key"),
    ("fact_orders", "payment_type_key", "dim_payment_type", "payment_type_key"),
    ("fact_order_items", "order_id", "fact_orders", "order_id"),
    ("fact_order_items", "product_key", "dim_product", "product_key"),
    ("fact_order_items", "seller_key", "dim_seller", "seller_key"),
    ("fact_order_items", "customer_key", "dim_customer", "customer_key"),
    ("fact_order_items", "order_date_key", "dim_date", "date_key"),
    ("dim_product", "category_key", "dim_product_category", "category_key"),
    ("dim_product", "seller_key", "dim_seller", "seller_key"),
]


def snapshot(folder=SNAPSHOT_DIR) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    for table in MARTS:
        con.execute(f"CREATE VIEW {table} AS SELECT * FROM '{(folder / table).as_posix()}.parquet'")
    return con


@pytest.fixture(scope="module")
def small_build(tmp_path_factory):
    folder = tmp_path_factory.mktemp("snapshot")
    build(seed=7, scale=0.05, db_path=folder / "w.duckdb", snapshot_dir=folder, quiet=True)
    return folder


def one(con, sql):
    return con.execute(sql).fetchone()[0]


@pytest.mark.parametrize("table", list(KEYS))
def test_keys_are_unique_and_not_null(table):
    con, cols = snapshot(), ", ".join(KEYS[table])
    assert one(con, f"SELECT COUNT(*) - COUNT(DISTINCT ({cols})) FROM {table}") == 0
    assert one(con, f"SELECT COUNT(*) FROM {table} WHERE ({cols}) IS NULL") == 0


@pytest.mark.parametrize("table,column,parent,key", REFERENCES)
def test_references_resolve(table, column, parent, key):
    sql = f"""SELECT COUNT(*) FROM {table} t LEFT JOIN {parent} p ON p.{key} = t.{column}
              WHERE t.{column} IS NOT NULL AND p.{key} IS NULL"""
    assert one(snapshot(), sql) == 0


def test_headline_numbers_match_the_ecommerce_project():
    # The same generator and transforms as the e-commerce project give the same totals.
    con = snapshot()
    revenue, orders = con.execute(
        "SELECT SUM(net_revenue), COUNT(*) FILTER (WHERE order_status <> 'cancelled') "
        "FROM fact_orders"
    ).fetchone()
    assert round(float(revenue) / 1e6, 2) == 3.50 and orders == 16_838


def test_order_revenue_equals_its_lines():
    sql = """SELECT COUNT(*) FROM fact_orders o
             JOIN (SELECT order_id, SUM(net_revenue) s FROM fact_order_items GROUP BY 1) l
               USING (order_id) WHERE l.s <> o.net_revenue"""
    assert one(snapshot(), sql) == 0


def test_no_column_comes_back_as_a_javascript_bigint():
    # BIGINT and HUGEINT arrive in the browser as BigInt, which charts and JSON cannot handle.
    con = snapshot()
    for table in MARTS:
        types = {r[1] for r in con.execute(f"DESCRIBE {table}").fetchall()}
        assert not types & {"BIGINT", "HUGEINT"}, (table, types)


def test_same_seed_gives_identical_snapshot(small_build, tmp_path):
    build(seed=7, scale=0.05, db_path=tmp_path / "w.duckdb", snapshot_dir=tmp_path, quiet=True)
    fingerprint = "SELECT md5(string_agg(t::VARCHAR, ',' ORDER BY order_id)) FROM fact_orders t"
    assert one(snapshot(small_build), fingerprint) == one(snapshot(tmp_path), fingerprint)


def test_committed_snapshot_matches_a_fresh_build(tmp_path):
    build(seed=42, scale=1.0, db_path=tmp_path / "w.duckdb", snapshot_dir=tmp_path, quiet=True)
    fresh, committed = snapshot(tmp_path), snapshot()
    for table, order in MARTS.items():
        sql = f"SELECT md5(string_agg(t::VARCHAR, '|' ORDER BY {order})) FROM {table} t"
        assert one(fresh, sql) == one(committed, sql), f"{table}: run `make data` and commit"
