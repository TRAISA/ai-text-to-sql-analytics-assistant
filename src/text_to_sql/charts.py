"""Headline numbers and charts for the case study, computed from the committed snapshot.

Styled like the web app: ink text, one chart blue, and a lighter blue for anything de-emphasised.
"""

from __future__ import annotations

from dataclasses import dataclass

import plotly.graph_objects as go

from text_to_sql.attacks import ATTACKS
from text_to_sql.context import build_system_prompt, semantic_layer
from text_to_sql.db import run_query, sandbox
from text_to_sql.guard import check
from text_to_sql.questions import DIFFICULTIES, load_questions
from text_to_sql.warehouse import MARTS

INK, PENCIL, GRID, MARK, MUTED = "#19233f", "#5b6578", "#d6dee5", "#2b4c9b", "#7d8db0"
FONT = dict(
    family="Atkinson Hyperlegible Next, Segoe UI, system-ui, sans-serif", size=14, color=INK
)

# Four ways to count "2026 sales" from the same data. Only the first is the agreed revenue.
_ORDERS_2026 = (
    "FROM fact_orders o JOIN dim_date d ON d.date_key = o.order_date_key WHERE d.year = 2026"
)
_LINES_2026 = (
    "FROM fact_order_items i JOIN dim_date d ON d.date_key = i.order_date_key "
    "WHERE d.year = 2026 AND NOT i.is_cancelled"
)
SALES_DEFINITIONS = [
    (
        "Agreed revenue",
        "net of cancellations and returns",
        f"SELECT SUM(o.net_revenue) {_ORDERS_2026}",
    ),
    (
        "Before returns",
        "cancellations removed, returns kept",
        f"SELECT SUM(i.line_amount) {_LINES_2026}",
    ),
    (
        "Money collected",
        "payments, including shipping",
        f"SELECT SUM(o.payment_total) {_ORDERS_2026}",
    ),
    (
        "Everything ordered",
        "cancelled orders included",
        f"SELECT SUM(o.items_amount) {_ORDERS_2026}",
    ),
]


@dataclass(frozen=True)
class Headline:
    tables: int
    definitions: int
    questions: int
    by_difficulty: dict[str, int]
    attacks: int
    attack_groups: dict[str, int]
    examples: int
    sales: list[tuple[str, str, float]]  # (name, note, amount)
    max_overstatement_pct: float
    max_overstatement: float
    prompt_chars: int
    hero_question: str
    hero_sql: str
    hero_value: float


def headline() -> Headline:
    con = sandbox()
    questions = load_questions()
    sales = [
        (name, note, float(con.execute(sql).fetchone()[0])) for name, note, sql in SALES_DEFINITIONS
    ]
    agreed = sales[0][2]
    worst = max(amount for _, _, amount in sales[1:])
    hero = next(q for q in questions if q.id == "e02")
    return Headline(
        tables=len(MARTS),
        definitions=len(semantic_layer()["metrics"]),
        questions=len(questions),
        by_difficulty={d: sum(q.difficulty == d for q in questions) for d in DIFFICULTIES},
        attacks=sum(len(group) for group in ATTACKS.values()),
        attack_groups={name: len(group) for name, group in ATTACKS.items()},
        examples=sum(q.demo for q in questions),
        sales=sales,
        max_overstatement_pct=100 * (worst / agreed - 1),
        max_overstatement=worst - agreed,
        prompt_chars=len(build_system_prompt()),
        hero_question=hero.question,
        hero_sql=hero.sql,
        hero_value=float(run_query(con, check(hero.sql)).rows[0][0]),
    )


def money(value: float, digits: int = 2) -> str:
    if abs(value) >= 1e6:
        return f"${value / 1e6:.{digits}f}M"
    if abs(value) >= 1e3:
        return f"${value / 1e3:.0f}K"
    return f"${value:,.0f}"


def money_ticks(top: float, count: int = 4) -> tuple[list[float], list[str]]:
    """Round money ticks from 0 to just above `top`, written like the labels: $50K, $1.5M."""
    step = next(s for s in (1e4, 2.5e4, 5e4, 1e5, 2.5e5, 5e5, 1e6) if top / s <= count)
    values = [i * step for i in range(int(top // step) + 2)]
    return values, ["$0" if v == 0 else money(v, digits=1).replace(".0M", "M") for v in values]


def _style(fig: go.Figure, title: str, height: int) -> go.Figure:
    fig.update_layout(
        title=dict(text=title, x=0, xanchor="left", font=dict(size=17, color=INK)),
        font=FONT,
        height=height,
        margin=dict(l=8, r=90, t=56, b=40),
        plot_bgcolor="white",
        paper_bgcolor="white",
        showlegend=False,
        bargap=0.38,
        hoverlabel=dict(bgcolor=INK, font_color="white", font_family=FONT["family"]),
    )
    fig.update_xaxes(
        gridcolor=GRID, zeroline=False, linecolor=GRID, tickfont=dict(color=PENCIL, size=12)
    )
    fig.update_yaxes(gridcolor=GRID, zeroline=False, tickfont=dict(color=INK, size=13))
    return fig


def sales_definitions(h: Headline) -> go.Figure:
    names = [
        f"{name}<br><span style='font-size:12px;color:{PENCIL}'>{note}</span>"
        for name, note, _ in h.sales
    ]
    amounts = [amount for _, _, amount in h.sales]
    fig = go.Figure(go.Bar(
        y=names, x=amounts, orientation="h",
        marker=dict(color=[MARK] + [MUTED] * (len(amounts) - 1), cornerradius=4),
        text=[money(a) for a in amounts], textposition="outside", cliponaxis=False,
        textfont=dict(color=INK, size=14), hovertemplate="%{text}<extra></extra>",
    ))  # fmt: skip
    fig.update_yaxes(autorange="reversed", ticksuffix="  ", showgrid=False)
    # Every bar carries its value, so an axis would only repeat them.
    fig.update_xaxes(visible=False, range=[0, max(amounts) * 1.12])
    title = f"Four ways to count 2026 sales give answers up to {h.max_overstatement_pct:.0f}% apart"
    return _style(fig, title, 330)


def example_answer() -> go.Figure:
    q = next(q for q in load_questions() if q.id == "m01")
    result = run_query(sandbox(), check(q.sql))
    months = [row[0] for row in result.rows]
    revenue = [float(row[1]) for row in result.rows]
    fig = go.Figure(go.Scatter(
        x=months, y=revenue, mode="lines", line=dict(color=MARK, width=2),
        fill="tozeroy", fillcolor="rgba(43,76,155,0.10)",
        hovertemplate="%{x|%b %Y}: $%{y:,.0f}<extra></extra>",
    ))  # fmt: skip
    fig.add_trace(go.Scatter(
        x=[months[-1]], y=[revenue[-1]], mode="markers+text",
        marker=dict(color=MARK, size=9, line=dict(color="white", width=2)),
        text=[money(revenue[-1])], textposition="middle right", textfont=dict(color=INK, size=14),
        hoverinfo="skip", cliponaxis=False,
    ))  # fmt: skip
    values, labels = money_ticks(max(revenue))
    fig.update_yaxes(
        tickvals=values,
        ticktext=labels,
        range=[0, values[-1]],
        tickfont=dict(color=PENCIL, size=12),
    )
    fig.update_xaxes(tickformat="%b", dtick="M1", showgrid=False)
    return _style(fig, "Example answer: monthly revenue in 2026, from the reference SQL", 300)


def evaluation_set(h: Headline) -> go.Figure:
    labels = {
        "easy": "Easy",
        "medium": "Medium",
        "hard": "Hard",
        "unanswerable": "Should be declined",
    }
    counts = [h.by_difficulty[d] for d in DIFFICULTIES]
    fig = go.Figure(go.Bar(
        y=[labels[d] for d in DIFFICULTIES], x=counts, orientation="h",
        marker=dict(color=MARK, cornerradius=4), text=counts, textposition="outside",
        cliponaxis=False, textfont=dict(color=INK, size=14),
        hovertemplate="%{y}: %{x}<extra></extra>",
    ))  # fmt: skip
    fig.update_yaxes(autorange="reversed", ticksuffix="  ", showgrid=False)
    fig.update_xaxes(range=[0, max(counts) * 1.15], dtick=5)
    return _style(fig, f"{h.questions} evaluation questions, by difficulty", 250)
