// Pick and draw the figure for a result: one highlighted number, a line over time, or bars.
// Hand-built SVG, one series at a time, so a single colour carries the data and text stays in ink.
// Mark specs follow the dataviz guidance: bars at most 24px with a 4px rounded data end,
// 2px lines, 8px end dots with a 2px paper ring, hairline grids, labels only where they help.

const NS = "http://www.w3.org/2000/svg";
const LABEL_KEYS = /^(year|quarter|month|week|day|day_of_week|date_key|.*_key|.*_id)$/;
const MONEY = /(revenue|sales|amount|value|cost|margin|price|aov|per_customer|spend|total)/;
const PERCENT = /(pct|percent|rate|share|growth)/;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}/;

// ---------- formatting ----------
export function kind(column) {
  if (PERCENT.test(column)) return "percent";
  if (MONEY.test(column) && !/(orders|units|count|customers|days)/.test(column)) return "money";
  return "number";
}

export function formatValue(value, column, { compact = false } = {}) {
  if (value === null || value === undefined) return "";
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (typeof value === "string") return ISO_DATE.test(value) ? formatDate(value) : value;
  const k = kind(column);
  if (k === "percent") return `${value.toLocaleString("en-CA", { maximumFractionDigits: 1 })}%`;
  const opts = compact && Math.abs(value) >= 10000
    ? { notation: "compact", maximumFractionDigits: 2 }
    : { maximumFractionDigits: Number.isInteger(value) ? 0 : 2, minimumFractionDigits: k === "money" && !Number.isInteger(value) ? 2 : 0 };
  const text = value.toLocaleString("en-CA", opts);
  return k === "money" ? (value < 0 ? `-$${text.slice(1)}` : `$${text}`) : text;
}

function formatDate(iso) {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  const date = new Date(Date.UTC(y, m - 1, d));
  if (d === 1) return date.toLocaleDateString("en-CA", { month: "short", year: "numeric", timeZone: "UTC" });
  return date.toLocaleDateString("en-CA", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}

const labelPart = (value, column) =>
  column === "quarter" ? `Q${value}` : column === "month" && typeof value === "number"
    ? new Date(Date.UTC(2026, value - 1, 1)).toLocaleDateString("en-CA", { month: "short", timeZone: "UTC" })
    : formatValue(value, column);

// ---------- choosing the form ----------
export function chooseFigure(columns, rows) {
  if (!rows.length) return { form: "empty" };
  const sample = rows.find((r) => r.some((v) => v !== null)) ?? rows[0];
  const isLabel = (i) => typeof sample[i] !== "number" || LABEL_KEYS.test(columns[i]);
  const labels = columns.map((_, i) => i).filter(isLabel);
  const metric = columns.findIndex((_, i) => !isLabel(i));
  if (metric === -1) return { form: "table" };
  if (rows.length === 1) return { form: "number", metric, labels };
  const timeIndex = labels.length === 1 && typeof sample[labels[0]] === "string" && ISO_DATE.test(sample[labels[0]]) ? labels[0] : -1;
  if (timeIndex !== -1 && rows.length >= 3) return { form: "line", metric, x: timeIndex };
  if (labels.length && rows.length <= 40) return { form: "bars", metric, labels };
  return { form: "table" };
}

// ---------- drawing helpers ----------
function el(name, attrs = {}, parent) {
  const node = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (parent) parent.appendChild(node);
  return node;
}

function niceTicks(min, max, count = 5) {
  if (min === max) { max = min + 1; }
  const span = max - min;
  const step0 = span / count;
  const mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= step0);
  const start = Math.floor(min / step) * step;
  const ticks = [];
  for (let t = start; t <= max + step * 0.5; t += step) ticks.push(Math.round(t * 1e6) / 1e6);
  return ticks;
}

// A bar from the baseline x0 to the data end x1, rounded (4px) only at the data end.
function barPath(x0, x1, y, h, r = 4) {
  const dir = x1 >= x0 ? 1 : -1;
  const len = Math.abs(x1 - x0);
  const rr = Math.min(r, len, h / 2);
  const end = x1;
  return `M${x0},${y} H${end - dir * rr} Q${end},${y} ${end},${y + rr} V${y + h - rr} Q${end},${y + h} ${end - dir * rr},${y + h} H${x0} Z`;
}

function tooltip(host) {
  let tip = host.querySelector(".tip");
  if (!tip) {
    tip = document.createElement("div");
    tip.className = "tip";
    tip.setAttribute("role", "status");
    host.appendChild(tip);
  }
  return {
    show(html, x, y) {
      tip.innerHTML = html;
      tip.style.left = `${Math.min(x, host.clientWidth - 180)}px`;
      tip.style.top = `${y}px`;
      tip.classList.add("on");
    },
    hide() { tip.classList.remove("on"); },
  };
}

const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

// ---------- the three figures ----------
function drawNumber(host, columns, rows, { metric, labels }) {
  const row = rows[0];
  const caption = labels.map((i) => labelPart(row[i], columns[i])).join(", ");
  const others = columns.map((c, i) => i).filter((i) => i !== metric && !labels.includes(i));
  host.innerHTML = `
    <figure class="figure-number">
      ${caption ? `<figcaption>${esc(caption)}</figcaption>` : ""}
      <p class="hero"><mark>${esc(formatValue(row[metric], columns[metric]))}</mark></p>
      <p class="hero-label">${esc(columns[metric].replaceAll("_", " "))}</p>
      ${others.length ? `<dl>${others.map((i) => `<div><dt>${esc(columns[i].replaceAll("_", " "))}</dt><dd>${esc(formatValue(row[i], columns[i]))}</dd></div>`).join("")}</dl>` : ""}
    </figure>`;
}

function drawBars(host, columns, rows, { metric, labels }) {
  const width = host.clientWidth || 640;
  const names = rows.map((r) => labels.map((i) => labelPart(r[i], columns[i])).join(" "));
  const values = rows.map((r) => r[metric] ?? 0);
  const labelWidth = Math.min(Math.max(...names.map((n) => n.length)) * 7.4 + 12, width * 0.38);
  const valueRoom = 86;
  const band = 32, bar = Math.min(20, band - 10), top = 8, bottom = 28;
  const height = top + band * rows.length + bottom;
  const lo = Math.min(0, ...values), hi = Math.max(0, ...values);
  const ticks = niceTicks(lo, hi, 4);
  const [t0, t1] = [Math.min(lo, ticks[0]), Math.max(hi, ticks.at(-1))];
  const x = (v) => labelWidth + ((v - t0) / (t1 - t0)) * (width - labelWidth - valueRoom);
  host.innerHTML = "";
  const svg = el("svg", { width, height, viewBox: `0 0 ${width} ${height}`, role: "img",
    "aria-label": `Bar chart of ${columns[metric].replaceAll("_", " ")} for ${rows.length} items` }, host);
  for (const t of ticks) {
    el("line", { x1: x(t), x2: x(t), y1: top - 4, y2: height - bottom + 4, class: "grid" }, svg);
    el("text", { x: x(t), y: height - 8, class: "axis", "text-anchor": "middle" }, svg).textContent =
      formatValue(t, columns[metric], { compact: true });
  }
  const tip = tooltip(host);
  rows.forEach((r, i) => {
    const y = top + i * band + (band - bar) / 2;
    const v = values[i];
    const g = el("g", { class: "bar", tabindex: 0, "aria-label": `${names[i]}: ${formatValue(v, columns[metric])}` }, svg);
    el("rect", { x: 0, y: top + i * band, width, height: band, class: "hit" }, g);
    const name = names[i].length * 7.4 > labelWidth - 12 ? `${names[i].slice(0, Math.floor((labelWidth - 24) / 7.4))}…` : names[i];
    el("text", { x: labelWidth - 10, y: y + bar / 2 + 4, class: "label", "text-anchor": "end" }, g).textContent = name;
    el("path", { d: barPath(x(0), x(v), y, bar), class: "mark" }, g);
    el("text", { x: x(v) + (v >= 0 ? 6 : -6), y: y + bar / 2 + 4, class: "value", "text-anchor": v >= 0 ? "start" : "end" }, g)
      .textContent = formatValue(v, columns[metric], { compact: true });
    const show = () => tip.show(`<strong>${esc(names[i])}</strong><br>${esc(formatValue(v, columns[metric]))}`, x(Math.max(v, 0)) + 8, y - 6);
    g.addEventListener("mouseenter", show);
    g.addEventListener("focus", show);
    g.addEventListener("mouseleave", tip.hide);
    g.addEventListener("blur", tip.hide);
  });
}

function drawLine(host, columns, rows, { metric, x: xi }) {
  const width = host.clientWidth || 640, height = 280;
  const left = 64, right = 96, top = 16, bottom = 30;
  const points = rows.map((r) => ({ t: Date.parse(r[xi]), label: r[xi], v: r[metric] ?? 0 }))
    .sort((a, b) => a.t - b.t);
  const values = points.map((p) => p.v);
  const ticks = niceTicks(Math.min(0, ...values), Math.max(...values), 4);
  const [y0, y1] = [ticks[0], ticks.at(-1)];
  const tMin = points[0].t, tMax = points.at(-1).t;
  const X = (t) => left + ((t - tMin) / (tMax - tMin || 1)) * (width - left - right);
  const Y = (v) => top + (1 - (v - y0) / (y1 - y0)) * (height - top - bottom);
  host.innerHTML = "";
  const svg = el("svg", { width, height, viewBox: `0 0 ${width} ${height}`, role: "img",
    "aria-label": `Line chart of ${columns[metric].replaceAll("_", " ")} over time` }, host);
  for (const t of ticks) {
    el("line", { x1: left, x2: width - right + 8, y1: Y(t), y2: Y(t), class: "grid" }, svg);
    el("text", { x: left - 8, y: Y(t) + 4, class: "axis", "text-anchor": "end" }, svg).textContent =
      formatValue(t, columns[metric], { compact: true });
  }
  const step = Math.ceil(points.length / Math.max(2, Math.floor((width - left - right) / 70)));
  points.forEach((p, i) => {
    if (i % step === 0 || i === points.length - 1) {
      el("text", { x: X(p.t), y: height - 8, class: "axis", "text-anchor": "middle" }, svg).textContent = formatValue(p.label, columns[xi]);
    }
  });
  const line = points.map((p, i) => `${i ? "L" : "M"}${X(p.t)},${Y(p.v)}`).join(" ");
  el("path", { d: `${line} L${X(tMax)},${Y(y0)} L${X(tMin)},${Y(y0)} Z`, class: "wash" }, svg);
  el("path", { d: line, class: "line" }, svg);
  const last = points.at(-1);
  el("circle", { cx: X(last.t), cy: Y(last.v), r: 4, class: "dot" }, svg);
  el("text", { x: X(last.t) + 10, y: Y(last.v) + 4, class: "value" }, svg).textContent =
    formatValue(last.v, columns[metric], { compact: true });
  // Crosshair and tooltip.
  const cross = el("line", { y1: top, y2: height - bottom, class: "cross" }, svg);
  const focus = el("circle", { r: 4, class: "dot focus" }, svg);
  const tip = tooltip(host);
  const overlay = el("rect", { x: left, y: top, width: width - left - right, height: height - top - bottom, class: "hit" }, svg);
  overlay.addEventListener("mousemove", (e) => {
    const box = svg.getBoundingClientRect();
    const mx = e.clientX - box.left;
    const p = points.reduce((best, q) => (Math.abs(X(q.t) - mx) < Math.abs(X(best.t) - mx) ? q : best));
    cross.setAttribute("x1", X(p.t)); cross.setAttribute("x2", X(p.t));
    focus.setAttribute("cx", X(p.t)); focus.setAttribute("cy", Y(p.v));
    svg.classList.add("hovering");
    tip.show(`<strong>${esc(formatValue(p.label, columns[xi]))}</strong><br>${esc(formatValue(p.v, columns[metric]))}`, X(p.t) + 10, Y(p.v) - 30);
  });
  overlay.addEventListener("mouseleave", () => { svg.classList.remove("hovering"); tip.hide(); });
}

export function drawFigure(host, columns, rows) {
  const choice = chooseFigure(columns, rows);
  host.dataset.form = choice.form;
  if (choice.form === "number") drawNumber(host, columns, rows, choice);
  else if (choice.form === "bars") drawBars(host, columns, rows, choice);
  else if (choice.form === "line") drawLine(host, columns, rows, choice);
  else host.innerHTML = "";
  return choice.form;
}
