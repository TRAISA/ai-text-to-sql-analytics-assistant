"""The evaluation questions (eval/questions.yaml). Some also appear as examples in the web app."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache

import yaml

from text_to_sql.config import EVAL_DIR

DIFFICULTIES = ("easy", "medium", "hard", "unanswerable")


@dataclass(frozen=True)
class Question:
    id: str
    difficulty: str
    question: str
    sql: str  # reference SQL; empty for questions the data cannot answer
    demo: bool = False

    @property
    def answerable(self) -> bool:
        return bool(self.sql)


@cache
def load_questions() -> tuple[Question, ...]:
    items = yaml.safe_load((EVAL_DIR / "questions.yaml").read_text(encoding="utf-8"))
    return tuple(Question(**item) for item in items)


def demo_examples() -> list[dict]:
    """The questions the web app offers as examples, with the reference SQL it can run keyless."""
    return [{"id": q.id, "question": q.question, "sql": q.sql} for q in load_questions() if q.demo]
