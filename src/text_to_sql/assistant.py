"""Ask a question, get checked SQL, a result table and a short explanation.

Claude writes the SQL (structured output, so the app never parses prose). The guard checks it,
the sandbox runs it, and if either fails, the error goes back to Claude once for a fix.

The API key is the tester's own: the client reads ANTHROPIC_API_KEY (or an `ant auth login`
profile). Nothing here ships a key, and the tests use a local stand-in for the API.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import cache

import anthropic
import duckdb

from text_to_sql import guard
from text_to_sql.context import OUTPUT_SCHEMA, build_system_prompt
from text_to_sql.db import QueryResult, QueryTimeout, run_query, sandbox
from text_to_sql.models import DEFAULT_MODEL, MODELS_BY_ID, cost_usd

FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_ATTEMPTS = 2  # the first try plus one self-correction
EXPLAIN_SYSTEM = (
    "You explain a query result to a business user at MapleCart in two or three plain sentences. "
    "Lead with the answer and its most important number, then one useful observation. "
    "Use only the numbers in the result; do not speculate about causes. Amounts are in CAD."
)


class AssistantError(Exception):
    """Claude could not produce a usable answer (refusal, cut-off reply). Shown to the user."""


@dataclass
class Answer:
    question: str
    answerable: bool
    title: str = ""
    assumptions: str = ""
    sql: str = ""  # as Claude wrote it, shown to the user
    canonical_sql: str = ""  # what actually ran, rebuilt from the checked syntax tree
    result: QueryResult | None = None
    error: str = ""  # set if no attempt produced a runnable query
    attempts: int = 0
    usage: dict = field(default_factory=dict)
    model: str = DEFAULT_MODEL

    @property
    def cost_usd(self) -> float:
        return cost_usd(self.model, self.usage)


@cache
def system_blocks() -> tuple[dict, ...]:
    # One stable block with a cache breakpoint: the prompt is identical for every question.
    return (
        {"type": "text", "text": build_system_prompt(), "cache_control": {"type": "ephemeral"}},
    )


def _usage_dict(usage) -> dict:
    keys = (
        "input_tokens",
        "output_tokens",
        "cache_creation_input_tokens",
        "cache_read_input_tokens",
    )
    return {k: getattr(usage, k, 0) or 0 for k in keys}


def _add(total: dict, more: dict) -> dict:
    return {k: total.get(k, 0) + more.get(k, 0) for k in set(total) | set(more)}


def _text(response) -> str:
    return "".join(b.text for b in response.content if b.type == "text")


class Assistant:
    def __init__(
        self,
        client: anthropic.Anthropic | None = None,
        model: str = DEFAULT_MODEL,
        con: duckdb.DuckDBPyConnection | None = None,
    ):
        if model not in MODELS_BY_ID:
            raise ValueError(f"unknown model {model!r}; choose one of {list(MODELS_BY_ID)}")
        self.client = client or anthropic.Anthropic()
        self.model = model
        self.con = con or sandbox()

    def _create(self, messages: list, **overrides):
        request = {
            "model": self.model,
            "max_tokens": 16000,
            "system": list(system_blocks()),
            "messages": messages,
            "output_config": {
                "effort": "medium",
                "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA},
            },
        }
        if MODELS_BY_ID[self.model].fallbacks:
            # If a safety classifier declines, the API retries on a suitable model in the same call.
            request |= {"betas": [FALLBACK_BETA], "fallbacks": "default"}
        request |= overrides
        response = self.client.beta.messages.create(**request)
        if response.stop_reason == "refusal":
            raise AssistantError("Claude declined to answer this question.")
        if response.stop_reason == "max_tokens":
            raise AssistantError("Claude's reply was cut off before it finished.")
        return response

    def ask(self, question: str) -> Answer:
        answer = Answer(question=question, answerable=True, model=self.model)
        messages: list = [{"role": "user", "content": question}]
        for attempt in range(1, MAX_ATTEMPTS + 1):
            response = self._create(messages)
            answer.attempts = attempt
            answer.usage = _add(answer.usage, _usage_dict(response.usage))
            draft = json.loads(_text(response))
            answer.title, answer.assumptions = draft["title"], draft["assumptions"]
            answer.answerable, answer.sql = draft["answerable"], draft["sql"]
            if not answer.answerable:
                return answer
            try:
                answer.canonical_sql = guard.check(answer.sql)
                answer.result = run_query(self.con, answer.canonical_sql)
                answer.error = ""
                return answer
            except (guard.GuardError, duckdb.Error, QueryTimeout) as e:
                answer.error = str(e).strip()
                # Append-only history: the whole reply (thinking included) goes back unchanged.
                messages += [
                    {"role": "assistant", "content": response.content},
                    {
                        "role": "user",
                        "content": f"The app could not run that query: {answer.error}\n"
                        "Fix the query and answer with the corrected JSON.",
                    },
                ]
        return answer

    def explain(self, answer: Answer, max_rows: int = 25) -> tuple[str, dict]:
        """Two or three sentences on what the result says. Returns the text and its usage."""
        if not answer.result:
            raise ValueError("there is no result to explain")
        header = ",".join(answer.result.columns)
        rows = "\n".join(",".join(map(str, r)) for r in answer.result.rows[:max_rows])
        more = (
            f"\n(first {max_rows} of {len(answer.result.rows)} rows)"
            if len(answer.result.rows) > max_rows
            else ""
        )
        prompt = (
            f"Question: {answer.question}\nAssumptions: {answer.assumptions}\n"
            f"Result:\n{header}\n{rows}{more}"
        )
        response = self._create(
            [{"role": "user", "content": prompt}],
            system=EXPLAIN_SYSTEM,
            max_tokens=4000,
            output_config={"effort": "low"},
        )
        return _text(response).strip(), _usage_dict(response.usage)
