"""The real Anthropic SDK talks to a local stand-in API: no key needed, nothing billed."""

from __future__ import annotations

import anthropic
import pytest

from text_to_sql.assistant import (
    EXPLAIN_SYSTEM,
    FALLBACK_BETA,
    Assistant,
    AssistantError,
)
from text_to_sql.context import OUTPUT_SCHEMA, build_system_prompt
from text_to_sql.db import sandbox
from text_to_sql.mock_api import MockAPI, draft, message
from text_to_sql.models import cost_usd

ORDERS_SQL = "SELECT COUNT(*) AS orders FROM fact_orders WHERE order_status <> 'cancelled'"


@pytest.fixture(scope="module")
def con():
    return sandbox()


def scripted(*replies):
    """A responder that plays back replies in order."""
    queue = list(replies)
    return lambda request: queue.pop(0)


def assistant(api, con, model="claude-opus-5-5"):
    client = anthropic.Anthropic(base_url=api.url, api_key="test-key", max_retries=0)
    return Assistant(client=client, model=model, con=con)


def test_answers_a_question_end_to_end(con):
    with MockAPI(scripted(draft(ORDERS_SQL, title="Orders"))) as api:
        answer = assistant(api, con).ask("How many orders have we had?")
    assert answer.answerable and answer.attempts == 1 and not answer.error
    assert answer.result.columns == ["orders"] and answer.result.rows == [(16838,)]
    assert answer.title == "Orders" and answer.sql == ORDERS_SQL


def test_request_uses_caching_structured_output_and_fallbacks(con):
    with MockAPI(scripted(draft(ORDERS_SQL))) as api:
        assistant(api, con).ask("How many orders?")
    body, headers = api.requests[0], api.headers[0]
    assert body["model"] == "claude-opus-5-5"
    assert body["system"] == [
        {"type": "text", "text": build_system_prompt(), "cache_control": {"type": "ephemeral"}}
    ]
    assert body["output_config"] == {
        "effort": "medium",
        "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA},
    }
    assert body["fallbacks"] == "default" and FALLBACK_BETA in headers["anthropic-beta"]
    assert body["messages"] == [{"role": "user", "content": "How many orders?"}]
    assert "test-key" in headers["authorization"]  # SDK 2.x sends the key as a bearer token


def test_haiku_is_sent_without_fallbacks(con):
    with MockAPI(scripted(draft(ORDERS_SQL))) as api:
        assistant(api, con, model="claude-haiku-5-5").ask("How many orders?")
    assert "fallbacks" not in api.requests[0] and "anthropic-beta" not in api.headers[0]


def test_a_failing_query_goes_back_once_for_a_fix(con):
    bad = draft("SELECT revenue FROM fact_orders")  # no such column
    with MockAPI(scripted(bad, draft(ORDERS_SQL))) as api:
        answer = assistant(api, con).ask("How many orders?")
    assert answer.attempts == 2 and answer.result.rows == [(16838,)] and not answer.error
    retry = api.requests[1]["messages"]
    assert [m["role"] for m in retry] == ["user", "assistant", "user"]
    assert retry[1]["content"] == bad["content"]  # the first reply goes back unchanged
    assert "could not run that query" in retry[2]["content"] and "revenue" in retry[2]["content"]


def test_a_guard_rejection_also_gets_one_fix(con):
    with MockAPI(scripted(draft("DELETE FROM fact_orders"), draft(ORDERS_SQL))) as api:
        answer = assistant(api, con).ask("How many orders?")
    assert answer.attempts == 2 and answer.result.rows == [(16838,)]
    assert "Only SELECT queries may run" in api.requests[1]["messages"][2]["content"]


def test_gives_up_after_the_second_failure(con):
    with MockAPI(scripted(draft("SELECT nope FROM fact_orders"), draft("SELECT x FROM y"))) as api:
        answer = assistant(api, con).ask("How many orders?")
    assert answer.attempts == 2 and answer.result is None and "Unknown table 'y'" in answer.error


def test_unanswerable_questions_run_no_sql(con):
    reply = draft("", answerable=False, assumptions="There is no web traffic data.")
    with MockAPI(scripted(reply)) as api:
        answer = assistant(api, con).ask("How many people visited the website?")
    assert not answer.answerable and answer.result is None and answer.attempts == 1
    assert answer.assumptions == "There is no web traffic data."


def test_refusals_and_cut_off_replies_raise_a_clear_error(con):
    with (
        MockAPI(scripted(message("", stop_reason="refusal"))) as api,
        pytest.raises(AssistantError, match="declined"),
    ):
        assistant(api, con).ask("?")
    with (
        MockAPI(scripted(message("{", stop_reason="max_tokens"))) as api,
        pytest.raises(AssistantError, match="cut off"),
    ):
        assistant(api, con).ask("?")


def test_usage_adds_up_across_attempts_and_prices_correctly(con):
    with MockAPI(scripted(draft("SELECT nope FROM fact_orders"), draft(ORDERS_SQL))) as api:
        answer = assistant(api, con).ask("How many orders?")
    assert answer.usage["input_tokens"] == 80 and answer.usage["cache_read_input_tokens"] == 6000
    usage = {"input_tokens": 1_000_000, "output_tokens": 1_000_000}
    assert cost_usd("claude-opus-5-5", usage) == pytest.approx(24.0)
    assert cost_usd("claude-opus-5-5", {"cache_read_input_tokens": 1_000_000}) == pytest.approx(0.4)


def test_explain_sends_the_result_without_structured_output(con):
    with MockAPI(scripted(draft(ORDERS_SQL), message("You had 16,838 orders."))) as api:
        a = assistant(api, con)
        text, usage = a.explain(a.ask("How many orders?"))
    body = api.requests[1]
    assert text == "You had 16,838 orders." and usage["output_tokens"] == 120
    assert body["system"] == EXPLAIN_SYSTEM and body["output_config"] == {"effort": "low"}
    assert "orders\n16838" in body["messages"][0]["content"]


def test_rejects_unknown_models(con):
    with pytest.raises(ValueError, match="unknown model"):
        Assistant(client=anthropic.Anthropic(api_key="x"), model="gpt-5", con=con)
