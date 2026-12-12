// Ask MapleCart: the page. Bring your own Claude API key; the data engine runs in this browser.
import { createEngine, GuardError, QueryTimeout } from "./engine.js";
import { AssistantError, ask, checkKey, costUsd, describeError, explain, makeClient } from "./claude.js";
import { drawFigure, formatValue } from "./chart.js";

const $ = (sel) => document.querySelector(sel);
const KEY = "ask-maplecart.key";
const MODEL = "ask-maplecart.model";
const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1"]);

const state = { config: null, engine: null, client: null, model: null, pending: null, answer: null, busy: false };

// A local stand-in for the API (python -m text_to_sql.mock_api) can be used on localhost only,
// so a link can never point the public site's requests, and a tester's key, anywhere else.
const params = new URLSearchParams(location.search);
const standIn = LOCAL_HOSTS.has(location.hostname) ? params.get("api") : null;

// ---------- key storage ----------
function storedKey() {
  return sessionStorage.getItem(KEY) || localStorage.getItem(KEY);
}
function saveKey(key, remember) {
  forgetKey();
  (remember ? localStorage : sessionStorage).setItem(KEY, key);
}
function forgetKey() {
  sessionStorage.removeItem(KEY);
  localStorage.removeItem(KEY);
}

function connect(key, model) {
  state.client = makeClient(key, standIn);
  state.model = model;
  localStorage.setItem(MODEL, model);
  renderConnection();
}

function renderConnection() {
  const status = $("#connection-status");
  const button = $("#connect-button");
  if (state.client) {
    const name = state.config.models.find((m) => m.id === state.model).name;
    status.textContent = standIn ? `Connected to the local stand-in API as ${name}` : `Connected to ${name}`;
    button.textContent = "Change key or model";
    $("#forget-button").hidden = false;
  } else {
    status.textContent = "Not connected. The example questions still work.";
    button.textContent = "Connect your Claude API key";
    $("#forget-button").hidden = true;
  }
}

// ---------- the dialog ----------
function openDialog() {
  const dialog = $("#connect-dialog");
  $("#dialog-error").textContent = "";
  $("#api-key").value = "";
  const current = state.model || localStorage.getItem(MODEL) || state.config.default_model;
  document.querySelectorAll('input[name="model"]').forEach((r) => { r.checked = r.value === current; });
  dialog.showModal();
  $("#api-key").focus();
}

async function submitDialog(event) {
  event.preventDefault();
  const key = $("#api-key").value.trim();
  const model = document.querySelector('input[name="model"]:checked').value;
  const remember = $("#remember").checked;
  const error = $("#dialog-error");
  if (!key) { error.textContent = "Paste your API key first."; return; }
  const button = $("#dialog-connect");
  button.disabled = true;
  button.textContent = "Checking the key";
  error.textContent = "";
  try {
    await checkKey(makeClient(key, standIn), model);
    saveKey(key, remember);
    connect(key, model);
    $("#connect-dialog").close();
    if (state.pending) {
      const question = state.pending;
      state.pending = null;
      askClaude(question);
    }
  } catch (e) {
    error.textContent = describeError(e);
  } finally {
    button.disabled = false;
    button.textContent = "Connect";
  }
}

// ---------- the answer sheet ----------
const STEPS = ["write", "check", "run"];

function resetSheet(question, byClaude) {
  $("#sheet").hidden = false;
  $("#sheet-question").textContent = question;
  $("#answer-title").textContent = "";
  $("#figure").innerHTML = "";
  $("#figure").dataset.form = "";
  $("#result-table").innerHTML = "";
  $("#table-note").textContent = "";
  $("#sql").hidden = true;
  $("#problem").hidden = true;
  $("#explain").hidden = true;
  $("#explain-text").textContent = "";
  $("#explain-cost").textContent = "";
  $("#margin").innerHTML = "";
  $("#step-write .step-name").textContent = byClaude ? "Claude writes the SQL" : "Take the reference SQL";
  for (const name of STEPS) setStep(name, "pending", "");
  $("#sheet").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
}

function setStep(name, status, detail) {
  const item = $(`#step-${name}`);
  item.dataset.status = status;
  item.querySelector(".step-detail").textContent = detail;
}

function showProblem(message) {
  const box = $("#problem");
  box.hidden = false;
  box.querySelector("p").textContent = message;
}

function note(title, body) {
  const div = document.createElement("div");
  div.className = "note";
  const h = document.createElement("h3");
  h.textContent = title;
  div.appendChild(h);
  if (typeof body === "string") {
    const p = document.createElement("p");
    p.textContent = body;
    div.appendChild(p);
  } else {
    div.appendChild(body);
  }
  $("#margin").appendChild(div);
}

function listOf(items) {
  const ul = document.createElement("ul");
  for (const text of items) {
    const li = document.createElement("li");
    li.textContent = text;
    ul.appendChild(li);
  }
  return ul;
}

function renderTable(columns, rows, truncated) {
  const table = $("#result-table");
  const numeric = columns.map((_, i) => rows.some((r) => typeof r[i] === "number"));
  const head = `<thead><tr>${columns.map((c, i) => `<th scope="col"${numeric[i] ? ' class="num"' : ""}>${escapeHtml(c)}</th>`).join("")}</tr></thead>`;
  const shown = rows.slice(0, 200);
  const body = shown.map((r) => `<tr>${r.map((v, i) => `<td${numeric[i] ? ' class="num"' : ""}>${escapeHtml(formatValue(v, columns[i]))}</td>`).join("")}</tr>`).join("");
  table.innerHTML = head + `<tbody>${body}</tbody>`;
  const notes = [];
  notes.push(plural(rows.length, "row"));
  if (rows.length > shown.length) notes.push(`showing the first ${shown.length}`);
  if (truncated) notes.push(`capped at ${state.config.guard.max_rows.toLocaleString("en-CA")}`);
  $("#table-note").textContent = notes.join(", ");
}

const plural = (n, word) => `${n.toLocaleString("en-CA")} ${word}${n === 1 ? "" : "s"}`;
const firstLine = (text) => text.split("\n")[0].trim();

const escapeHtml = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

function renderAnswer(answer) {
  state.answer = answer;
  // The question is already the sheet's heading; repeat Claude's title only if it adds something.
  const same = (answer.title || "").replace(/[.?!]$/, "").toLowerCase() === answer.question.replace(/[.?!]$/, "").toLowerCase();
  $("#answer-title").textContent = same ? "" : answer.title || "";
  const { columns, rows, truncated } = answer.result;
  drawFigure($("#figure"), columns, rows);
  renderTable(columns, rows, truncated);
  $("#sql").hidden = false;
  $("#sql code").textContent = answer.sql.trim();
  $("#explain").hidden = !state.client || !answer.byClaude || !rows.length;
}

function renderMargin(answer) {
  if (answer.byClaude) {
    const name = state.config.models.find((m) => m.id === answer.model).name;
    const fixed = answer.attempts > 1 ? ` Its first query failed (${firstLine(answer.failures[0].error)}), so the app sent the error back and Claude fixed it.` : "";
    note("Who wrote the SQL", `${name}.${fixed}`);
  } else {
    note("Who wrote the SQL", "MapleCart's BI team. This is the reference answer from the evaluation set; no AI was used. Connect your Claude API key to let Claude write the SQL instead.");
  }
  if (answer.assumptions) note("Assumptions", answer.assumptions);
  if (answer.canonical) {
    note("Checks it passed", listOf([
      "One statement, and a SELECT",
      `Reads only the ${state.config.tables.length} published tables`,
      "No file, network or system functions",
      `Ran on a read-only copy in this browser, capped at ${state.config.guard.max_rows.toLocaleString("en-CA")} rows`,
    ]));
  }
  if (answer.byClaude) {
    const cost = costUsd(state.config, answer.model, answer.usage);
    const u = answer.usage;
    const tokens = u.input_tokens + u.cache_creation_input_tokens + u.cache_read_input_tokens + u.output_tokens;
    note("Cost on your key", `About $${cost.toFixed(3)} US (${tokens.toLocaleString("en-CA")} tokens, ${u.cache_read_input_tokens.toLocaleString("en-CA")} of them read from the prompt cache).`);
  }
}

async function ensureEngine() {
  if (state.engine && !state.engine.dead) return state.engine;
  setEngineStatus("Restarting the data engine");
  state.engine = await createEngine(state.config, location.href);
  setEngineStatus(engineReadyText());
  return state.engine;
}

async function runReference(example) {
  if (state.busy) return;
  state.busy = true;
  const answer = { question: example.question, sql: example.sql, title: "", byClaude: false };
  resetSheet(example.question, false);
  try {
    setStep("write", "done", "From the evaluation set");
    const engine = await ensureEngine();
    setStep("check", "active", "Checking the query");
    answer.canonical = await engine.check(example.sql);
    setStep("check", "done", "Passed");
    setStep("run", "active", "Running it on the data");
    const started = performance.now();
    answer.result = await engine.run(answer.canonical);
    setStep("run", "done", `${plural(answer.result.rows.length, "row")} in ${Math.round(performance.now() - started)} ms`);
    renderAnswer(answer);
  } catch (e) {
    failActiveStep();
    showProblem(e.message);
  } finally {
    renderMargin(answer);
    state.busy = false;
  }
}

function failActiveStep() {
  const active = document.querySelector('.steps li[data-status="active"]');
  if (active) active.dataset.status = "failed";
}

async function askClaude(question) {
  if (state.busy) return;
  if (!state.client) {
    state.pending = question;
    openDialog();
    return;
  }
  state.busy = true;
  $("#ask-button").disabled = true;
  resetSheet(question, true);
  let answer = { question, byClaude: true, model: state.model, usage: { input_tokens: 0, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }, attempts: 0 };
  const started = performance.now();
  try {
    const engine = await ensureEngine();
    let current = "write";
    const step = (name, detail) => {
      if (name !== current) setStep(current, "done", name === "write" ? "Rejected; asking Claude to fix it" : stepDone(current));
      current = name;
      setStep(name, "active", detail);
    };
    const stepDone = (name) => (name === "write" ? "Done" : name === "check" ? "Passed" : "Done");
    answer = { ...(await ask({ client: state.client, config: state.config, model: state.model, engine, question, step })), byClaude: true };
    if (!answer.answerable) {
      setStep("write", "done", "Claude says the data cannot answer this");
      setStep("check", "skipped", "Nothing to check");
      setStep("run", "skipped", "Nothing to run");
      $("#answer-title").textContent = "The data cannot answer this question";
      showProblem(answer.assumptions);
    } else if (answer.error) {
      failActiveStep();
      showProblem(`Claude's query could not run, even after one fix: ${firstLine(answer.error)}`);
    } else {
      if (answer.attempts > 1) setStep("write", "done", "Fixed after one failed query");
      setStep("run", "done", `${plural(answer.result.rows.length, "row")}, ${((performance.now() - started) / 1000).toFixed(1)} s in total`);
      renderAnswer(answer);
    }
  } catch (e) {
    failActiveStep();
    if (e instanceof QueryTimeout) showProblem(`The query was stopped: ${e.message}. Try a narrower question.`);
    else if (e instanceof AssistantError || e instanceof GuardError) showProblem(e.message);
    else showProblem(describeError(e));
  } finally {
    renderMargin(answer);
    state.busy = false;
    $("#ask-button").disabled = false;
  }
}

async function explainAnswer() {
  const button = $("#explain-button");
  button.disabled = true;
  button.textContent = "Claude is reading the result";
  try {
    const { text, usage } = await explain({ client: state.client, config: state.config, model: state.answer.model, answer: state.answer });
    $("#explain-text").textContent = text;
    const cost = costUsd(state.config, state.answer.model, usage);
    $("#explain-cost").textContent = `This explanation cost about $${cost.toFixed(3)} US.`;
  } catch (e) {
    $("#explain-text").textContent = describeError(e);
  } finally {
    button.disabled = false;
    button.textContent = "Explain this result";
  }
}

function downloadCsv() {
  const { columns, rows } = state.answer.result;
  const cell = (v) => (v === null ? "" : /[",\n]/.test(String(v)) ? `"${String(v).replaceAll('"', '""')}"` : String(v));
  const csv = [columns.join(","), ...rows.map((r) => r.map(cell).join(","))].join("\n");
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  link.download = "maplecart-answer.csv";
  link.click();
  URL.revokeObjectURL(link.href);
}

function setEngineStatus(text) {
  $("#engine-status").textContent = text;
}
const engineReadyText = () => `The data is loaded in your browser: ${state.config.tables.length} tables of MapleCart orders, January 2025 to November 2026.`;

// ---------- start ----------
async function start() {
  state.config = await (await fetch("assistant.json")).json();
  const list = $("#model-options");
  for (const m of state.config.models) {
    const label = document.createElement("label");
    label.className = "model-option";
    label.innerHTML = `<input type="radio" name="model" value="${m.id}"> <span><strong>${m.name}</strong> ${m.note} <span class="price">$${m.input_per_mtok} in, $${m.output_per_mtok} out per million tokens</span></span>`;
    list.appendChild(label);
  }
  const examples = $("#examples");
  for (const ex of state.config.examples) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = ex.question;
    button.addEventListener("click", () => {
      $("#question").value = ex.question;
      if (state.client) askClaude(ex.question);
      else runReference(ex);
    });
    examples.appendChild(button);
  }
  if (standIn) $("#stand-in").hidden = false;
  const key = storedKey();
  if (key) connect(key, localStorage.getItem(MODEL) || state.config.default_model);
  else renderConnection();

  $("#connect-button").addEventListener("click", openDialog);
  $("#forget-button").addEventListener("click", () => { forgetKey(); state.client = null; renderConnection(); });
  $("#connect-form").addEventListener("submit", submitDialog);
  $("#dialog-cancel").addEventListener("click", () => { state.pending = null; $("#connect-dialog").close(); });
  $("#ask-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const question = $("#question").value.trim();
    if (question) askClaude(question);
  });
  $("#explain-button").addEventListener("click", explainAnswer);
  $("#csv-button").addEventListener("click", downloadCsv);
  let resizeTimer;
  addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      if (state.answer?.result) drawFigure($("#figure"), state.answer.result.columns, state.answer.result.rows);
    }, 150);
  });

  try {
    setEngineStatus("Loading the data engine. The first visit downloads about 35 MB, once.");
    state.engine = await createEngine(state.config, location.href);
    setEngineStatus(engineReadyText());
    document.body.dataset.ready = "true";
    // A link such as app/?example=m03 opens with that example already answered (reference SQL).
    const linked = state.config.examples.find((ex) => ex.id === params.get("example"));
    if (linked) {
      $("#question").value = linked.question;
      await runReference(linked);
      document.body.dataset.answered = "true";
    }
  } catch (e) {
    setEngineStatus(`The data engine could not start in this browser: ${e.message}`);
  }
}

start();
