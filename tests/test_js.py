"""Run the JavaScript unit tests (tests/js) with Node, when Node is installed."""

from __future__ import annotations

import shutil
import subprocess

import pytest

from text_to_sql.config import PROJECT_ROOT

NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_chart_rules_in_javascript():
    result = subprocess.run(
        [NODE, "--test", "tests/js/chart.test.mjs"],
        cwd=PROJECT_ROOT, capture_output=True, text=True, timeout=120,
    )  # fmt: skip
    assert result.returncode == 0, result.stdout + result.stderr
