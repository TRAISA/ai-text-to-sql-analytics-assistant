"""Project paths. The data snapshot is the same set of Parquet files the web app loads."""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = PROJECT_ROOT / "sql"
SITE_DIR = PROJECT_ROOT / "site"
APP_DIR = SITE_DIR / "app"
SNAPSHOT_DIR = APP_DIR / "data"  # committed: the web app and the evaluation both read it
WAREHOUSE_PATH = PROJECT_ROOT / "data" / "warehouse.duckdb"  # local build output, gitignored
SEMANTIC_LAYER_PATH = PROJECT_ROOT / "semantic_layer.yaml"
EVAL_DIR = PROJECT_ROOT / "eval"

load_dotenv(PROJECT_ROOT / ".env")  # only ANTHROPIC_API_KEY, and only for `make eval`
