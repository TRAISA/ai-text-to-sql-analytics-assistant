"""Build the public case study: a static web page and a PDF, from the committed snapshot.

    site/index.html                              case study page; links to the live app in site/app/
    site/ai-analytics-assistant-case-study.pdf   the same content, laid out for print
    docs/images/*.png                            chart images for the README

The web page loads plotly.js from its CDN. The PDF and images are rendered by headless Chrome or
Edge from versions with plotly.js inlined. Set CHROME_PATH if the browser is not found.

    python -m text_to_sql.report            # page, PDF and README images
    python -m text_to_sql.report --no-pdf   # page only
"""

from __future__ import annotations

import argparse
import html
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from string import Template

import plotly.offline
from plotly.graph_objects import Figure

from text_to_sql import charts
from text_to_sql.attacks import ATTACKS
from text_to_sql.config import PROJECT_ROOT, SITE_DIR

IMAGES_DIR = PROJECT_ROOT / "docs" / "images"
PDF_NAME = "ai-analytics-assistant-case-study.pdf"
REPO_URL = "https://github.com/TRAISA/ai-text-to-sql-analytics-assistant"
LINKEDIN_URL = "https://www.linkedin.com/in/raisatariktapti/"
PRINT_WIDTH = 690  # px: a US Letter page minus margins
PAGE = Template((Path(__file__).parent / "templates" / "case_study.html").read_text("utf-8"))
BROWSER_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "google-chrome",
    "chromium",
    "chromium-browser",
    "microsoft-edge",
]
FONTS_CSS = "https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible+Next:wght@400;600;700&display=swap"
PRINT_HEIGHTS = {"sales": 300, "example": 260, "evaluation": 220}
README_IMAGES = {"sales": "definitions.png", "example": "example_answer.png"}
STOPPED_BY = {
    "Change or delete data": "The parser: only SELECT may run",
    "Copy data out or attach other databases": "The parser: only SELECT may run",
    "Change the engine or its settings": "The parser; settings are locked too",
    "Hide a second statement": "The parser: one statement only",
    "Read files or URLs": "The syntax tree check; the sandbox has no file or network access",
    "Read the engine's catalogue or settings": "The syntax tree check: published tables only",
    "Not a valid query over the published tables": "The parser and the table check",
}

# On phones, chart titles written for a desktop width would be cut off: re-wrap them to fit.
# Bar labels lose their grey second line, so the bars keep enough width to compare.
MOBILE_JS = """<script>
window.addEventListener("load", function () {
  if (window.innerWidth >= 760) return;
  var maxChars = Math.max(24, Math.floor(window.innerWidth / 12));
  document.querySelectorAll(".js-plotly-plot").forEach(function (div) {
    var title = (div.layout && div.layout.title && div.layout.title.text) || "";
    var words = title.replace(/<br>/g, " ").split(" "), lines = [], line = "";
    words.forEach(function (w) {
      if ((line + " " + w).trim().length > maxChars) { lines.push(line.trim()); line = w; }
      else { line += " " + w; }
    });
    lines.push(line.trim());
    Plotly.relayout(div, {"title.text": lines.join("<br>"), "title.font.size": 15,
                          "margin.t": 28 + 20 * lines.length, "margin.r": 70});
    var bars = div.data.filter(function (t) { return t.type === "bar" && t.orientation === "h"; });
    if (bars.length) {
      Plotly.restyle(div, {y: bars.map(function (t) {
        return t.y.map(function (label) { return String(label).split("<br>")[0]; });
      })}, div.data.map(function (t, i) { return i; }).filter(function (i) {
        return div.data[i].type === "bar" && div.data[i].orientation === "h";
      }));
    }
  });
});
</script>"""


def _figures(h: charts.Headline, mode: str) -> dict[str, Figure]:
    figs = {
        "sales": charts.sales_definitions(h),
        "example": charts.example_answer(),
        "evaluation": charts.evaluation_set(h),
    }
    for name, fig in figs.items():
        if mode == "print":
            fig.update_layout(width=PRINT_WIDTH, height=PRINT_HEIGHTS[name], title_font_size=15)
        elif mode == "image":
            fig.update_layout(width=900)
    return figs


def _chart_html(name: str, fig: Figure, static: bool) -> str:
    config = {"staticPlot": True} if static else {"displayModeBar": False, "responsive": True}
    # A fixed div id keeps the generated page identical from build to build.
    body = fig.to_html(
        full_html=False, include_plotlyjs=False, div_id=f"chart-{name}", config=config
    )
    return f'<div class="chart">{body}</div>'


def _attack_table(h: charts.Headline) -> str:
    rows = []
    for group, queries in ATTACKS.items():
        example = next(sql for sql in queries.values() if sql.strip())
        rows.append(
            f"<tr><td>{html.escape(group)}</td><td class='num'>{len(queries)}</td>"
            f"<td><code>{html.escape(example)}</code></td><td>{html.escape(STOPPED_BY[group])}</td></tr>"
        )
    head = (
        "<tr><th>What the query tries to do</th><th class='num'>Tried</th>"
        "<th>Example</th><th>What stops it</th></tr>"
    )
    return f"<table class='data'><thead>{head}</thead><tbody>{''.join(rows)}</tbody></table>"


def build_html(mode: str = "web") -> str:
    """Render the case study. mode: 'web' or 'print'."""
    h = charts.headline()
    static = mode != "web"
    figs = {name: _chart_html(name, fig, static) for name, fig in _figures(h, mode).items()}
    if static:
        plotly_js = f'<script type="text/javascript">{plotly.offline.get_plotlyjs()}</script>'
    else:
        version = plotly.offline.get_plotlyjs_version()
        plotly_js = (
            f'<script src="https://cdn.plot.ly/plotly-{version}.min.js" charset="utf-8"></script>'
        )
    sales = {f"sales_{i}": charts.money(amount) for i, (_, _, amount) in enumerate(h.sales)}
    values = {
        "plotly_js": plotly_js,
        "pdf_name": PDF_NAME,
        "repo_url": REPO_URL,
        "linkedin_url": LINKEDIN_URL,
        "body_class": "print" if mode == "print" else "web",
        "mobile_js": "" if static else MOBILE_JS,
        "tables": str(h.tables),
        "definitions": str(h.definitions),
        "questions": str(h.questions),
        "attacks": str(h.attacks),
        "examples": str(h.examples),
        "easy": str(h.by_difficulty["easy"]),
        "medium": str(h.by_difficulty["medium"]),
        "hard": str(h.by_difficulty["hard"]),
        "unanswerable": str(h.by_difficulty["unanswerable"]),
        "overstatement_pct": f"{h.max_overstatement_pct:.1f}%",
        "overstatement": charts.money(h.max_overstatement),
        "prompt_tokens": f"{round(h.prompt_chars / 4, -2):,.0f}",
        "hero_question": html.escape(h.hero_question),
        "hero_sql": html.escape(h.hero_sql.strip()),
        "hero_value": f"${h.hero_value:,.2f}",
        "attack_table": _attack_table(h),
        **sales,
        **{f"chart_{name}": chart for name, chart in figs.items()},
    }
    return PAGE.substitute(values)


def find_browser() -> str | None:
    if os.getenv("CHROME_PATH"):
        return os.environ["CHROME_PATH"]
    for candidate in BROWSER_CANDIDATES:
        if Path(candidate).is_file():
            return candidate
        if found := shutil.which(candidate):
            return found
    return None


def _headless(args: list[str], html_text: str) -> None:
    browser = find_browser()
    if browser is None:
        raise RuntimeError("Chrome or Edge not found; set CHROME_PATH or use --no-pdf")
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "page.html"
        page.write_text(html_text, encoding="utf-8")
        subprocess.run(
            [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
             f"--user-data-dir={Path(tmp) / 'profile'}", "--virtual-time-budget=20000",
             *args, page.as_uri()],
            check=True, capture_output=True, timeout=180,
        )  # fmt: skip


def print_pdf(html_text: str, pdf_path: Path) -> None:
    _headless(["--no-pdf-header-footer", f"--print-to-pdf={pdf_path}"], html_text)
    if not pdf_path.exists() or pdf_path.stat().st_size == 0:
        raise RuntimeError(f"the browser did not write {pdf_path}")


def write_images() -> list[Path]:
    figs = _figures(charts.headline(), "image")
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    js = f"<script>{plotly.offline.get_plotlyjs()}</script>"
    written = []
    for name, filename in README_IMAGES.items():
        fig = figs[name]
        chart = _chart_html(name, fig, static=True).replace('class="chart"', "")
        doc = (
            f'<!doctype html><html><head><meta charset="utf-8">{js}'
            f'<link rel="stylesheet" href="{FONTS_CSS}">'
            "<style>body{margin:0;background:#fff}</style></head><body>"
            f"{chart}</body></html>"
        )
        path = IMAGES_DIR / filename
        _headless(
            [f"--window-size={fig.layout.width},{fig.layout.height}", f"--screenshot={path}"], doc
        )
        written.append(path)
    return written


def build_site(out_dir: Path = SITE_DIR, pdf: bool = True) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    index = out_dir / "index.html"
    index.write_text(build_html(), encoding="utf-8", newline="\n")
    written = [index]
    if pdf:
        pdf_path = out_dir / PDF_NAME
        print_pdf(build_html("print"), pdf_path)
        written += [pdf_path, *write_images()]
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the static case study (web page + PDF).")
    parser.add_argument("--no-pdf", action="store_true", help="skip the PDF and README images")
    args = parser.parse_args()
    pdf = not args.no_pdf
    if pdf and find_browser() is None:
        print("Chrome or Edge not found (set CHROME_PATH): building the web page only")
        pdf = False
    for path in build_site(pdf=pdf):
        print(f"wrote {path.relative_to(PROJECT_ROOT)} ({path.stat().st_size / 1024:,.0f} KB)")


if __name__ == "__main__":
    main()
