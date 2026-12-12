// Unit tests for the browser app's chart rules (site/app/chart.js), run with Node's test runner.
// chart.js is a browser module with no package.json around it, so it is loaded as a data: URL.
import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const source = readFileSync(new URL("../../site/app/chart.js", import.meta.url), "utf8");
const { chooseFigure, formatValue, kind } = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

test("one row with one number is a highlighted figure", () => {
  assert.equal(chooseFigure(["revenue"], [[1793649.87]]).form, "number");
  assert.equal(chooseFigure(["seller_name", "revenue"], [["Bluewater", 175089.25]]).form, "number");
});

test("dates in the first column make a line", () => {
  const rows = [["2026-01-01", 1], ["2026-02-01", 2], ["2026-03-01", 3]];
  assert.deepEqual(chooseFigure(["month", "revenue"], rows), { form: "line", metric: 1, x: 0 });
});

test("categories make bars, and year plus quarter become one label", () => {
  const provinces = Array.from({ length: 13 }, (_, i) => [`P${i}`, 100 - i]);
  assert.equal(chooseFigure(["province", "customers"], provinces).form, "bars");
  const quarters = [[2025, 1, 10], [2025, 2, 12]];
  assert.deepEqual(chooseFigure(["year", "quarter", "new_customers"], quarters), { form: "bars", metric: 2, labels: [0, 1] });
});

test("no number to plot, too many rows, or no rows fall back to the table", () => {
  assert.equal(chooseFigure(["category_name"], [["Decor"], ["Kitchen"]]).form, "table");
  const many = Array.from({ length: 41 }, (_, i) => [`c${i}`, i]);
  assert.equal(chooseFigure(["name", "value"], many).form, "table");
  assert.equal(chooseFigure(["revenue"], []).form, "empty");
});

test("values are formatted by what the column holds", () => {
  assert.equal(kind("revenue"), "money");
  assert.equal(kind("gross_margin_pct"), "percent");
  assert.equal(kind("orders"), "number");
  assert.equal(formatValue(1793649.87, "revenue"), "$1,793,649.87");
  assert.equal(formatValue(48.2, "gross_margin_pct"), "48.2%");
  assert.equal(formatValue(4649, "customers"), "4,649");
  assert.equal(formatValue("2026-01-01", "month"), "Jan 2026");
  assert.equal(formatValue(200000, "revenue", { compact: true }), "$200K");
  assert.equal(formatValue(-12.5, "revenue"), "-$12.50");
  assert.equal(formatValue(null, "revenue"), "");
});
