"""Static checks on the browser app: security policy, no keys, and parity with the Python code.

The app's behaviour was checked in a browser against the local stand-in API (README, "How to
run"). These tests keep the parts that must never drift from drifting.
"""

from __future__ import annotations

import re

import pytest

from text_to_sql import assistant
from text_to_sql.config import APP_DIR, SITE_DIR

INDEX = (APP_DIR / "index.html").read_text(encoding="utf-8")
APP_JS = (APP_DIR / "app.js").read_text(encoding="utf-8")
CLAUDE_JS = (APP_DIR / "claude.js").read_text(encoding="utf-8")
ENGINE_JS = (APP_DIR / "engine.js").read_text(encoding="utf-8")


def csp() -> dict[str, list[str]]:
    policy = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', INDEX).group(1)
    return {d.split()[0]: d.split()[1:] for d in (p.strip() for p in policy.split(";")) if d}


def test_network_requests_can_only_reach_the_expected_places():
    assert set(csp()["connect-src"]) == {
        "'self'",
        "https://api.anthropic.com",
        "https://cdn.jsdelivr.net",
        "https://extensions.duckdb.org",
        "http://127.0.0.1:8787",
        "http://localhost:8787",
    }


def test_scripts_cannot_be_injected_inline():
    policy = csp()
    assert "'unsafe-inline'" not in policy["script-src"] and "*" not in policy["script-src"]
    assert policy["object-src"] == ["'none'"] and policy["base-uri"] == ["'none'"]


def test_no_api_key_is_shipped():
    for path in SITE_DIR.rglob("*"):
        if path.is_file() and path.suffix in {".html", ".js", ".json", ".css"}:
            text = path.read_text(encoding="utf-8")
            assert not re.search(r"sk-ant-[A-Za-z0-9_-]{8,}", text), path


def test_the_stand_in_api_only_works_on_this_machine():
    assert 'new Set(["localhost", "127.0.0.1"])' in APP_JS
    assert 'LOCAL_HOSTS.has(location.hostname) ? params.get("api") : null' in APP_JS


def test_libraries_are_pinned_to_exact_versions():
    urls = re.findall(
        r"https://cdn\.jsdelivr\.net/npm/(@?[\w./-]+?)@([\w.-]+)/", CLAUDE_JS + ENGINE_JS
    )
    assert {name for name, _ in urls} == {"@anthropic-ai/sdk", "@duckdb/duckdb-wasm"}
    assert all(re.fullmatch(r"\d+\.\d+\.\d+", version) for _, version in urls), urls


def test_browser_and_python_send_the_same_requests():
    assert f'FALLBACK_BETA = "{assistant.FALLBACK_BETA}"' in CLAUDE_JS
    # The prompt text itself contains semicolons, so end at the statement's closing quote.
    statement = CLAUDE_JS.split("const EXPLAIN_SYSTEM =")[1].split('";\n')[0] + '"'
    js_explain = "".join(re.findall(r'"([^"]*)"', statement))
    assert js_explain == assistant.EXPLAIN_SYSTEM
    assert "MAX_ATTEMPTS = 2" in CLAUDE_JS and assistant.MAX_ATTEMPTS == 2
    assert 'effort: "medium"' in CLAUDE_JS and 'cache_control: { type: "ephemeral" }' in CLAUDE_JS


def test_browser_guard_reads_its_rules_from_the_shared_config():
    assert "this.rules.allowed_tables" in ENGINE_JS
    assert "this.rules.blocked_function_prefixes" in ENGINE_JS
    for line in ("SET enable_external_access = false", "SET lock_configuration = true"):
        assert line in ENGINE_JS


@pytest.mark.parametrize(
    "name", ["index.html", "app.js", "claude.js", "engine.js", "chart.js", "app.css"]
)
def test_app_files_exist(name):
    assert (APP_DIR / name).stat().st_size > 500
