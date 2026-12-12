"""The committed case study must match the committed snapshot (no database or browser needed)."""

from __future__ import annotations

import re

from text_to_sql import charts
from text_to_sql.report import IMAGES_DIR, PDF_NAME, README_IMAGES, SITE_DIR, build_html


def test_committed_page_matches_the_data():
    committed = (SITE_DIR / "index.html").read_text(encoding="utf-8")
    assert committed == build_html(), "site/index.html is stale: run `make report`"


def test_page_has_every_section_and_no_unfilled_placeholders():
    page = build_html()
    for heading in ("The business problem", "Key findings", "What the build shows",
                    "Recommendations", "How it's built"):  # fmt: skip
        assert heading in page
    assert not re.search(r"\$[a-z_]+\b", page.split("<script", 1)[0])
    assert page.count('id="chart-') == 3
    assert 'href="app/"' in page  # the case study links to the live app


def test_headline_numbers():
    h = charts.headline()
    assert (h.tables, h.questions, h.attacks, h.examples) == (8, 37, 30, 8)
    assert h.sales[0][0] == "Agreed revenue" and round(h.sales[0][2]) == 1_793_650
    assert all(amount > h.sales[0][2] for _, _, amount in h.sales[1:])
    assert h.hero_value == h.sales[0][2]  # the worked example is the agreed revenue


def test_print_version_needs_no_network_for_charts():
    page = build_html("print")
    assert "cdn.plot.ly" not in page.split("<style>", 1)[0]
    assert "<script src=" not in page and page.count('{"staticPlot": true') == 3


def test_pdf_and_readme_images_are_committed():
    assert (SITE_DIR / PDF_NAME).stat().st_size > 50_000
    for filename in README_IMAGES.values():
        assert (IMAGES_DIR / filename).stat().st_size > 5_000
