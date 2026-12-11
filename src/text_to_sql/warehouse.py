"""Build the MapleCart warehouse in DuckDB and export the marts as a read-only Parquet snapshot.

The snapshot in site/app/data/ is what the assistant queries, in the browser and in the
evaluation alike. AI-written SQL never runs against the warehouse itself.

    uv run python -m text_to_sql.warehouse --seed 42 --scale 1.0
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import duckdb

from text_to_sql.config import SNAPSHOT_DIR, SQL_DIR, WAREHOUSE_PATH
from text_to_sql.generate import generate

# Mart tables the assistant may query, with the order each Parquet file is written in, so a
# rebuild with the same seed writes the same rows in the same order.
MARTS = {
    "dim_date": "date_key",
    "dim_product_category": "category_key",
    "dim_seller": "seller_key",
    "dim_product": "product_key",
    "dim_payment_type": "payment_type_key",
    "dim_customer": "customer_key",
    "fact_orders": "order_id",
    "fact_order_items": "order_id, line_no",
}


def build(
    seed: int = 42,
    scale: float = 1.0,
    db_path: Path = WAREHOUSE_PATH,
    snapshot_dir: Path = SNAPSHOT_DIR,
    quiet: bool = False,
) -> dict[str, int]:
    """Generate the data, load staging, run the transforms, export the marts. Returns row counts."""
    say = (lambda *a: None) if quiet else print
    started = time.perf_counter()
    tables = generate(seed=seed, scale=scale)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_path.unlink(missing_ok=True)
    with duckdb.connect(str(db_path)) as con:
        con.execute((SQL_DIR / "ddl" / "staging.sql").read_text(encoding="utf-8"))
        for name, df in tables.items():
            con.register("incoming", df)
            con.execute(f"INSERT INTO staging.{name} BY NAME SELECT * FROM incoming")
            con.unregister("incoming")
        for step in sorted((SQL_DIR / "transforms").glob("*.sql")):
            con.execute(step.read_text(encoding="utf-8"))
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        counts = {}
        for table, order in MARTS.items():
            path = (snapshot_dir / f"{table}.parquet").as_posix()
            con.execute(
                f"COPY (SELECT * FROM marts.{table} ORDER BY {order}) "
                f"TO '{path}' (FORMAT parquet, COMPRESSION zstd)"
            )
            counts[table] = con.execute(f"SELECT COUNT(*) FROM marts.{table}").fetchone()[0]
    say(f"built in {time.perf_counter() - started:.1f}s (seed {seed}, scale {scale})")
    for table, n in counts.items():
        say(f"  {table:<22} {n:>8,} rows")
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--scale", type=float, default=1.0)
    args = parser.parse_args()
    build(args.seed, args.scale)
    from text_to_sql.context import write_app_config  # needs the snapshot just written

    print(f"wrote {write_app_config().relative_to(SNAPSHOT_DIR.parents[2])}")


if __name__ == "__main__":
    main()
