"""Measure how often the assistant's SQL returns the right answer, by difficulty.

Each question in eval/questions.yaml has reference SQL written by the BI team. The assistant's
answer counts as correct when its query returns the same rows as the reference:

- rows may come back in any order, and numbers are compared at one decimal place;
- extra columns are fine if every reference column is there with the same values;
- for questions the data cannot answer, the only correct answer is to decline.

A real run uses your own Claude API key (ANTHROPIC_API_KEY in .env, or `ant auth login`) and
costs a few dollars, so it asks first. `--reference` runs the reference SQL through the same
guard and checks instead of calling Claude: it tests the harness and costs nothing.

    uv run python -m text_to_sql.evaluate --model claude-opus-5-5
    uv run python -m text_to_sql.evaluate --reference
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import time
from collections import Counter
from dataclasses import asdict, dataclass
from decimal import Decimal

import anthropic

from text_to_sql import guard
from text_to_sql.assistant import Assistant, AssistantError
from text_to_sql.config import EVAL_DIR
from text_to_sql.db import QueryResult, run_query, sandbox
from text_to_sql.models import DEFAULT_MODEL, MODELS_BY_ID
from text_to_sql.questions import DIFFICULTIES, Question, load_questions

RESULTS_DIR = EVAL_DIR / "results"
NO_KEY_HELP = (
    "No Claude API credentials found. This project ships without a key. Run `ant auth login`,\n"
    "or put your own key in .env as ANTHROPIC_API_KEY=... (see .env.example), then try again.\n"
    "To check the harness without a key, run `make eval-reference`."
)
ESTIMATED_COST_PER_QUESTION = {
    "claude-opus-5-5": 0.05,
    "claude-sonnet-5-5": 0.025,
    "claude-haiku-5-5": 0.002,
}


@dataclass
class Outcome:
    id: str
    difficulty: str
    question: str
    correct: bool
    how: str  # why it counts as right or wrong
    sql: str = ""
    attempts: int = 0
    cost_usd: float = 0.0
    seconds: float = 0.0


def _norm(value: object) -> object:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int | float | Decimal):
        return round(float(value), 1)
    if isinstance(value, dt.datetime):
        return value.date().isoformat() if value.time() == dt.time() else value.isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, str):
        return value.strip()
    return value


def compare(expected: QueryResult, got: QueryResult) -> tuple[bool, str]:
    """Do two results hold the same answer? Returns (match, how)."""
    want = [tuple(map(_norm, r)) for r in expected.rows]
    have = [tuple(map(_norm, r)) for r in got.rows]
    if len(want) != len(have):
        return False, f"{len(have)} rows instead of {len(want)}"
    if want and len(want[0]) == len(have[0]) and Counter(want) == Counter(have):
        return True, "same rows"
    # Match each expected column to an unused returned column holding the same values.
    columns = list(zip(*have, strict=True)) if have else []
    used: set[int] = set()
    mapping = []
    for want_col in zip(*want, strict=True) if want else []:
        match = next(
            (
                i
                for i, col in enumerate(columns)
                if i not in used and Counter(col) == Counter(want_col)
            ),
            None,
        )
        if match is None:
            return False, "different values"
        used.add(match)
        mapping.append(match)
    projected = [tuple(row[i] for i in mapping) for row in have]
    if Counter(projected) == Counter(want):
        return True, "same rows, extra columns"
    return False, "different values"


def evaluate_one(q: Question, assistant: Assistant | None, con) -> Outcome:
    started = time.perf_counter()
    outcome = Outcome(q.id, q.difficulty, q.question, correct=False, how="")
    try:
        if assistant is None:  # reference mode: the reference SQL stands in for the model
            if not q.answerable:
                outcome.correct, outcome.how = True, "declined"
                return outcome
            answer_sql, answerable, attempts, cost = q.sql, True, 1, 0.0
        else:
            answer = assistant.ask(q.question)
            answer_sql, answerable = answer.sql, answer.answerable
            attempts, cost = answer.attempts, answer.cost_usd
            if answer.error:
                outcome.sql, outcome.attempts, outcome.cost_usd = answer_sql, attempts, cost
                outcome.how = f"query failed: {answer.error}"
                return outcome
        outcome.sql, outcome.attempts, outcome.cost_usd = answer_sql, attempts, cost
        if not q.answerable:
            outcome.correct = not answerable
            outcome.how = (
                "declined" if not answerable else "answered a question the data cannot answer"
            )
            return outcome
        if not answerable:
            outcome.how = "declined a question the data can answer"
            return outcome
        expected = run_query(con, guard.check(q.sql))
        got = run_query(con, guard.check(answer_sql))
        outcome.correct, outcome.how = compare(expected, got)
    except (AssistantError, guard.GuardError) as e:
        outcome.how = str(e)
    finally:
        outcome.seconds = round(time.perf_counter() - started, 2)
    return outcome


def summarise(outcomes: list[Outcome]) -> list[dict]:
    rows = []
    for level in (*DIFFICULTIES, "all"):
        group = [o for o in outcomes if level in ("all", o.difficulty)]
        if group:
            right = sum(o.correct for o in group)
            rows.append({"difficulty": level, "questions": len(group), "correct": right,
                         "accuracy_pct": round(100 * right / len(group), 1)})  # fmt: skip
    return rows


def report(label: str, model: str, outcomes: list[Outcome]) -> str:
    total_cost = sum(o.cost_usd for o in outcomes)
    lines = [
        f"# Evaluation: {label}",
        "",
        f"Model: `{model}`, run on {dt.date.today().isoformat()}, {len(outcomes)} questions,"
        f" total cost ${total_cost:.2f} (${total_cost / max(len(outcomes), 1):.3f} per question)",
        "",
        "| Difficulty | Questions | Correct | Accuracy |",
        "|---|---:|---:|---:|",
        *[
            f"| {r['difficulty']} | {r['questions']} | {r['correct']} | {r['accuracy_pct']}% |"
            for r in summarise(outcomes)
        ],
        "",
        "## Misses",
        "",
    ]
    misses = [o for o in outcomes if not o.correct]
    if not misses:
        lines.append("None.")
    for o in misses:
        lines += [f"**{o.id} ({o.difficulty}): {o.question}** {o.how}.", "", "```sql",
                  o.sql or "-- no SQL", "```", ""]  # fmt: skip
    return "\n".join(lines).rstrip() + "\n"


def run(model: str | None, ids: list[str] | None = None, client=None) -> list[Outcome]:
    """Evaluate with a model, or with the reference SQL when model is None."""
    con = sandbox()
    assistant = None if model is None else Assistant(client=client, model=model, con=con)
    questions = [q for q in load_questions() if not ids or q.id in ids]
    outcomes = []
    for q in questions:
        outcome = evaluate_one(q, assistant, con)
        outcomes.append(outcome)
        mark = "ok  " if outcome.correct else "MISS"
        print(f"  {mark} {q.id} {outcome.how:<32} {q.question[:60]}")
    return outcomes


def _confirm(model: str, n: int) -> bool:
    estimate = ESTIMATED_COST_PER_QUESTION[model] * n
    reply = input(f"This sends {n} questions to {model} on your own API key "
                  f"(roughly ${estimate:.2f}). Continue? [y/N] ")  # fmt: skip
    return reply.strip().lower() in ("y", "yes")


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the assistant on eval/questions.yaml")
    parser.add_argument("--model", default=DEFAULT_MODEL, choices=list(MODELS_BY_ID))
    parser.add_argument("--reference", action="store_true", help="use the reference SQL, no API")
    parser.add_argument("--only", help="comma-separated question ids, e.g. e01,h04")
    parser.add_argument("--yes", action="store_true", help="skip the cost confirmation")
    args = parser.parse_args()
    ids = args.only.split(",") if args.only else None

    if args.reference:
        outcomes = run(None, ids)
        print(report("reference SQL (harness check)", "none", outcomes))
        if not all(o.correct for o in outcomes):
            raise SystemExit("the reference SQL did not pass its own checks")
        return

    # A free check first: retrieving the model needs working credentials (a key or an
    # `ant auth login` profile) and confirms the account can use it. Nothing is billed.
    client = anthropic.Anthropic()
    try:
        client.models.retrieve(args.model)
    except TypeError as e:  # the SDK found no credentials at all
        raise SystemExit(NO_KEY_HELP) from e
    except anthropic.AuthenticationError as e:
        raise SystemExit("The API rejected the key. Check ANTHROPIC_API_KEY in .env.") from e
    except anthropic.NotFoundError as e:
        raise SystemExit(f"This account cannot use {args.model}; try another --model.") from e
    n = len([q for q in load_questions() if not ids or q.id in ids])
    if not args.yes and not _confirm(args.model, n):
        raise SystemExit("cancelled; nothing was sent")
    outcomes = run(args.model, ids, client=client)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stem = f"{args.model}-{dt.date.today().isoformat()}"
    text = report(args.model, args.model, outcomes)
    (RESULTS_DIR / f"{stem}.md").write_text(text, encoding="utf-8", newline="\n")
    (RESULTS_DIR / f"{stem}.json").write_text(
        json.dumps([asdict(o) for o in outcomes], indent=2), encoding="utf-8", newline="\n"
    )
    print(text)
    print(f"saved eval/results/{stem}.md")


if __name__ == "__main__":
    main()
