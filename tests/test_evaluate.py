"""The evaluation harness: result comparison, scoring and the run loop (no key needed)."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import anthropic
import pytest

from text_to_sql.db import QueryResult
from text_to_sql.evaluate import compare, report, run, summarise
from text_to_sql.mock_api import MockAPI, draft, reference_responder
from text_to_sql.questions import DIFFICULTIES, load_questions


def result(columns, rows):
    return QueryResult(columns, rows, truncated=False)


def test_the_question_set_is_balanced_and_unique():
    qs = load_questions()
    assert len(qs) >= 35 and len({q.id for q in qs}) == len(qs)
    assert len({q.question for q in qs}) == len(qs)
    assert {q.difficulty for q in qs} == set(DIFFICULTIES)
    assert sum(q.demo for q in qs) == 8 and all(q.answerable for q in qs if q.demo)


def test_no_evaluation_question_is_also_a_prompt_example():
    from text_to_sql.context import semantic_layer

    examples = {e["question"] for e in semantic_layer()["examples"]}
    assert not examples & {q.question for q in load_questions()}


@pytest.mark.parametrize(
    "got,match",
    [
        (result(["a", "b"], [("ON", 10), ("QC", 5)]), "same rows"),
        (result(["a", "b"], [("QC", 5), ("ON", 10)]), "same rows"),  # order is free
        (result(["n", "p"], [(10, "ON"), (5, "QC")]), "same rows, extra columns"),  # swapped
        (result(["p", "n", "x"], [("ON", 10, 1), ("QC", 5, 2)]), "same rows, extra columns"),
        (result(["a", "b"], [("ON", Decimal("10.04")), ("QC", 5.0)]), "same rows"),  # rounding
    ],
)
def test_compare_accepts_equivalent_results(got, match):
    expected = result(["province", "customers"], [("ON", 10), ("QC", 5)])
    assert compare(expected, got) == (True, match)


@pytest.mark.parametrize(
    "got,reason",
    [
        (result(["a", "b"], [("ON", 10)]), "1 rows instead of 2"),
        (result(["a", "b"], [("ON", 11), ("QC", 5)]), "different values"),
        (result(["a"], [("ON",), ("QC",)]), "different values"),  # a column is missing
        (result(["a", "b"], [("ON", 5), ("QC", 10)]), "different values"),  # values swapped
    ],
)
def test_compare_rejects_different_answers(got, reason):
    expected = result(["province", "customers"], [("ON", 10), ("QC", 5)])
    assert compare(expected, got) == (False, reason)


def test_compare_treats_dates_and_timestamps_alike():
    a = result(["m"], [(dt.date(2026, 1, 1),)])
    b = result(["m"], [(dt.datetime(2026, 1, 1),)])
    assert compare(a, b)[0]


def test_reference_run_scores_every_question():
    outcomes = run(None)
    assert all(o.correct for o in outcomes), [o for o in outcomes if not o.correct]
    assert summarise(outcomes)[-1] == {
        "difficulty": "all", "questions": len(outcomes), "correct": len(outcomes),
        "accuracy_pct": 100.0,
    }  # fmt: skip


def test_model_run_through_the_real_sdk_and_a_stand_in_api():
    with MockAPI(reference_responder) as api:
        client = anthropic.Anthropic(base_url=api.url, api_key="test-key", max_retries=0)
        outcomes = run("claude-sonnet-5-5", ids=["e01", "h04", "u01"], client=client)
    assert [o.correct for o in outcomes] == [True, True, True]
    assert [o.how for o in outcomes] == ["same rows", "same rows", "declined"]
    assert all(r["model"] == "claude-sonnet-5-5" for r in api.requests)


def test_wrong_answers_are_reported_with_their_sql():
    wrong = draft("SELECT COUNT(*) AS orders FROM fact_orders")  # counts cancelled orders too
    with MockAPI(lambda request: wrong) as api:
        client = anthropic.Anthropic(base_url=api.url, api_key="test-key", max_retries=0)
        outcomes = run("claude-opus-5-5", ids=["e01", "u02"], client=client)
    assert [o.correct for o in outcomes] == [False, False]
    assert outcomes[1].how == "answered a question the data cannot answer"
    text = report("test", "claude-opus-5-5", outcomes)
    assert "| all | 2 | 0 | 0.0% |" in text and "SELECT COUNT(*) AS orders FROM fact_orders" in text
