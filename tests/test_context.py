"""The prompt must describe every table, column and definition, and every example must work."""

from __future__ import annotations

import json

import pytest

from text_to_sql.context import (
    APP_CONFIG_PATH,
    OUTPUT_SCHEMA,
    app_config,
    build_system_prompt,
    semantic_layer,
)
from text_to_sql.db import run_query, sandbox
from text_to_sql.guard import check
from text_to_sql.warehouse import MARTS


@pytest.fixture(scope="module")
def prompt():
    return build_system_prompt()


def test_prompt_is_stable_so_the_cache_can_reuse_it(prompt):
    assert build_system_prompt() == prompt


def test_prompt_lists_every_table_and_column(prompt):
    con = sandbox()
    for table in MARTS:
        assert f"\n{table}: " in prompt
        for column, *_ in con.execute(f"DESCRIBE {table}").fetchall():
            assert f"  {column} " in prompt, f"{table}.{column} missing from the prompt"


def test_prompt_has_every_agreed_definition(prompt):
    layer = semantic_layer()
    for name, spec in layer["metrics"].items():
        assert f"- {name}" in prompt and spec["definition"] in prompt
    for rule in layer["time_rules"] + layer["answer_rules"]:
        assert rule in prompt


def test_known_values_match_the_data(prompt):
    assert "'cancelled', 'delivered', 'shipped'" in prompt
    assert "'Bedding', 'Decor', 'Furniture', 'Kitchen', 'Lighting', 'Outdoor'" in prompt


def test_semantic_layer_describes_only_real_columns():
    con, layer = sandbox(), semantic_layer()
    assert set(layer["tables"]) == set(MARTS)
    for table, spec in layer["tables"].items():
        columns = {c for c, *_ in con.execute(f"DESCRIBE {table}").fetchall()}
        assert set(spec.get("columns", {})) <= columns, table


@pytest.mark.parametrize("example", semantic_layer()["examples"], ids=lambda e: e["question"])
def test_every_prompt_example_passes_the_guard_and_runs(example):
    result = run_query(sandbox(), check(example["sql"]))
    assert result.rows, example["question"]


def test_output_schema_is_strict():
    assert OUTPUT_SCHEMA["additionalProperties"] is False
    assert set(OUTPUT_SCHEMA["required"]) == set(OUTPUT_SCHEMA["properties"])


def test_committed_app_config_is_up_to_date():
    committed = json.loads(APP_CONFIG_PATH.read_text(encoding="utf-8"))
    fresh = app_config(committed.get("examples"))
    assert committed == fresh, "site/app/assistant.json is stale: run `make data`"
