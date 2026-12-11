"""Build the assistant's system prompt from the semantic layer and the snapshot's real schema.

The prompt is built once and is byte-for-byte stable, so Claude's prompt cache can reuse it for
every question. `make app-config` (run by `make data`) writes it, with everything else the web
app needs, to site/app/assistant.json: the browser and the evaluation send the same prompt.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

import duckdb
import yaml

from text_to_sql import models
from text_to_sql.config import APP_DIR, SEMANTIC_LAYER_PATH, SNAPSHOT_DIR
from text_to_sql.db import MAX_ROWS, TIMEOUT_S
from text_to_sql.guard import ALLOWED_TABLES, BLOCKED_FUNCTION_PREFIXES
from text_to_sql.warehouse import MARTS

APP_CONFIG_PATH = APP_DIR / "assistant.json"

# Claude answers with this JSON (structured outputs), so the app never has to dig SQL out of prose.
OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "answerable": {"type": "boolean"},
        "sql": {"type": "string"},
        "title": {"type": "string"},
        "assumptions": {"type": "string"},
    },
    "required": ["answerable", "sql", "title", "assumptions"],
    "additionalProperties": False,
}

# Text columns with few distinct values: listing them stops guesses like 'Canceled' or 'BC.'.
KNOWN_VALUE_COLUMNS = [
    ("fact_orders", "order_status"),
    ("dim_product_category", "category_name"),
    ("dim_payment_type", "payment_type_name"),
    ("dim_customer", "province"),
]

INTRO = """\
You are the analytics assistant for MapleCart's business team. You turn a question asked in
plain English into one DuckDB SQL query over MapleCart's sales marts. The app checks your query,
runs it on a read-only copy of the data and shows the result as a table and a chart, so the
people reading it will trust the numbers: use the agreed definitions below exactly, and say
which assumptions you made."""

OUTPUT_RULES = """\
Answer with JSON only:
- answerable: false if the data below cannot answer the question (for example, it asks about
  website traffic, marketing spend, stock levels or people's names); then leave sql empty and
  explain what is missing in assumptions.
- sql: one DuckDB SELECT statement, without a trailing semicolon.
- title: a short title for the result, in sentence case, such as "Revenue by category, 2026".
- assumptions: one or two plain sentences on the definitions and dates you applied, for example
  "Revenue excludes cancelled orders and returns; last quarter means July to September 2026."

If the app reports that your query failed, return the corrected JSON."""


@cache
def semantic_layer(path: Path = SEMANTIC_LAYER_PATH) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _snapshot_connection(snapshot_dir: Path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    for table in MARTS:
        path = (snapshot_dir / f"{table}.parquet").as_posix()
        con.execute(f"CREATE VIEW {table} AS SELECT * FROM '{path}'")
    return con


def _tables_section(layer: dict, con: duckdb.DuckDBPyConnection) -> str:
    lines = []
    for table in MARTS:
        spec = layer["tables"][table]
        notes = spec.get("columns", {})
        lines.append(f"{table}: {spec['grain']}")
        for name, dtype, *_ in con.execute(f"DESCRIBE {table}").fetchall():
            note = f" -- {notes[name]}" if name in notes else ""
            lines.append(f"  {name} {dtype}{note}")
        lines.append("")
    return "\n".join(lines).rstrip()


def _known_values_section(con: duckdb.DuckDBPyConnection) -> str:
    lines = []
    for table, column in KNOWN_VALUE_COLUMNS:
        rows = con.execute(f"SELECT DISTINCT {column} FROM {table} ORDER BY 1").fetchall()
        values = [r[0] for r in rows]
        lines.append(f"{table}.{column}: " + ", ".join(repr(v) for v in values))
    return "\n".join(lines)


def _metrics_section(layer: dict) -> str:
    lines = []
    for name, spec in layer["metrics"].items():
        aka = f" (also: {', '.join(spec['also_called'])})" if spec.get("also_called") else ""
        lines.append(f"- {name}{aka}: {spec['definition']}")
    return "\n".join(lines)


def _examples_section(layer: dict) -> str:
    blocks = []
    for ex in layer["examples"]:
        blocks.append(f"Question: {ex['question']}\nSQL:\n{ex['sql'].strip()}")
    return "\n\n".join(blocks)


def build_system_prompt(snapshot_dir: Path = SNAPSHOT_DIR) -> str:
    layer = semantic_layer()
    con = _snapshot_connection(snapshot_dir)
    period = layer["data_period"]
    bullets = lambda items: "\n".join(f"- {item}" for item in items)  # noqa: E731
    sections = [
        INTRO,
        f"<company>\n{layer['company']}. SQL dialect: {layer['dialect']}. Data runs from "
        f"{period['first_day']} to {period['last_day']}; answer as if today is {period['today']}."
        "\n</company>",
        f"<tables>\n{_tables_section(layer, con)}\n</tables>",
        f"<known_values>\n{_known_values_section(con)}\n</known_values>",
        f"<joins>\n{bullets(layer['joins'])}\n</joins>",
        f"<metrics>\nAgreed definitions. Use them exactly.\n{_metrics_section(layer)}\n</metrics>",
        f"<time_rules>\n{bullets(layer['time_rules'])}\n</time_rules>",
        f"<answer_rules>\n{bullets(layer['answer_rules'])}\n</answer_rules>",
        f"<examples>\n{_examples_section(layer)}\n</examples>",
        OUTPUT_RULES,
    ]
    return "\n\n".join(sections) + "\n"


def app_config(examples: list[dict] | None = None) -> dict:
    """Everything the browser app needs, so it and the Python code cannot drift apart."""
    return {
        "system_prompt": build_system_prompt(),
        "output_schema": OUTPUT_SCHEMA,
        "tables": list(MARTS),
        "guard": {
            "allowed_tables": sorted(ALLOWED_TABLES),
            "blocked_function_prefixes": list(BLOCKED_FUNCTION_PREFIXES),
            "max_rows": MAX_ROWS,
            "timeout_s": TIMEOUT_S,
        },
        "models": [
            {
                "id": m.id,
                "name": m.name,
                "note": m.note,
                "input_per_mtok": m.input_per_mtok,
                "output_per_mtok": m.output_per_mtok,
                "fallbacks": m.fallbacks,
            }
            for m in models.MODELS
        ],
        "default_model": models.DEFAULT_MODEL,
        "examples": examples or [],
    }


def write_app_config(path: Path = APP_CONFIG_PATH, examples: list[dict] | None = None) -> Path:
    text = json.dumps(app_config(examples), indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


if __name__ == "__main__":
    prompt = build_system_prompt()
    print(prompt)
    print(f"--- {len(prompt):,} characters")
