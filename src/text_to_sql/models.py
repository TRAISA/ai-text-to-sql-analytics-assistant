"""Claude models a tester can pick, with list prices for the cost estimate shown per question.

Prices are USD per million tokens (Anthropic's published list prices, checked December 2026).
Cache writes cost 1.25x input and cache reads 0.1x input on every model.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Model:
    id: str
    name: str
    input_per_mtok: float
    output_per_mtok: float
    note: str
    fallbacks: bool  # supports server-side refusal fallbacks


MODELS = [
    Model("claude-opus-5-5", "Claude Opus 5.5", 4.00, 20.00, "Most accurate. Recommended.", True),
    Model("claude-sonnet-5-5", "Claude Sonnet 5.5", 2.00, 10.00, "About half the cost.", True),
    Model("claude-haiku-5-5", "Claude Haiku 5.5", 0.10, 0.50, "Cheapest and fastest.", False),
]
MODELS_BY_ID = {m.id: m for m in MODELS}
DEFAULT_MODEL = MODELS[0].id


def cost_usd(model_id: str, usage: dict) -> float:
    """Cost of one response from its usage counts (input, cache write, cache read, output)."""
    m = MODELS_BY_ID[model_id]
    per_input = m.input_per_mtok / 1e6
    return (
        usage.get("input_tokens", 0) * per_input
        + usage.get("cache_creation_input_tokens", 0) * per_input * 1.25
        + usage.get("cache_read_input_tokens", 0) * per_input * 0.10
        + usage.get("output_tokens", 0) * m.output_per_mtok / 1e6
    )
