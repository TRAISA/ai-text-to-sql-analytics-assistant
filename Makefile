# MapleCart AI analytics assistant. Run `make help` for the targets.
# Recipes are single commands so they work in both sh (Linux/macOS, CI) and cmd (Windows).

PY = uv run python -m text_to_sql

.PHONY: help setup data run app eval eval-reference report test lint format clean

help:
	@echo setup           - install Python dependencies (no database server needed)
	@echo data            - build the MapleCart warehouse in DuckDB and export the Parquet snapshot
	@echo run             - data, then check the evaluation harness with the reference SQL (no key)
	@echo app             - serve the assistant at http://localhost:8000/app/ (bring your own Claude API key)
	@echo eval            - run the evaluation questions through Claude (needs ANTHROPIC_API_KEY in .env)
	@echo eval-reference  - check the evaluation harness with the reference SQL (no key, no cost)
	@echo report          - build the case study page and its PDF (needs Chrome or Edge)
	@echo test            - run the tests (the model is mocked; no key needed)
	@echo lint            - check code style with ruff
	@echo clean           - delete caches and the local warehouse file

setup:
	uv sync --all-groups

data:
	$(PY).warehouse --seed 42 --scale 1.0

run: data eval-reference

app:
	$(PY).serve

eval:
	$(PY).evaluate

eval-reference:
	$(PY).evaluate --reference

report:
	$(PY).report

test:
	uv run pytest

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff format .
	uv run ruff check --fix .

clean:
	$(PY).clean
