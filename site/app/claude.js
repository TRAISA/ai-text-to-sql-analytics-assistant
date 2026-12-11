// Talking to Claude with the tester's own key, the same way src/text_to_sql/assistant.py does:
// one cached system prompt, structured JSON output, refusal fallbacks on Opus and Sonnet, and one
// self-correction if the guard or the engine rejects the query.
import Anthropic from "https://cdn.jsdelivr.net/npm/@anthropic-ai/sdk@1.20.0/+esm";
import { GuardError, QueryTimeout } from "./engine.js";

export const FALLBACK_BETA = "server-side-fallback-2026-07-01";
const MAX_ATTEMPTS = 2;
const EXPLAIN_SYSTEM =
  "You explain a query result to a business user at MapleCart in two or three plain sentences. " +
  "Lead with the answer and its most important number, then one useful observation. " +
  "Use only the numbers in the result; do not speculate about causes. Amounts are in CAD.";

export class AssistantError extends Error {}

export function makeClient(apiKey, baseURL) {
  // The key goes from this browser straight to the API (or to a local stand-in on localhost).
  return new Anthropic({ apiKey, dangerouslyAllowBrowser: true, maxRetries: 2, ...(baseURL ? { baseURL } : {}) });
}

// Free check that the key works and the account can use the model. Nothing is billed.
export async function checkKey(client, model) {
  await client.models.retrieve(model);
}

export function describeError(e) {
  if (e instanceof Anthropic.AuthenticationError) return "The API rejected this key. Check it and connect again.";
  if (e instanceof Anthropic.PermissionDeniedError) return "This key cannot use that model. Try another model.";
  if (e instanceof Anthropic.NotFoundError) return "This account cannot use that model. Try another model.";
  if (e instanceof Anthropic.RateLimitError) return "Your account hit its rate limit. Wait a minute and try again.";
  if (e instanceof Anthropic.APIConnectionError) return "Could not reach the Claude API. Check your connection.";
  if (e instanceof Anthropic.APIError) return `The Claude API returned an error (${e.status}). Try again.`;
  return e?.message || String(e);
}

const usageOf = (u) => ({
  input_tokens: u?.input_tokens ?? 0,
  output_tokens: u?.output_tokens ?? 0,
  cache_creation_input_tokens: u?.cache_creation_input_tokens ?? 0,
  cache_read_input_tokens: u?.cache_read_input_tokens ?? 0,
});
const addUsage = (a, b) => Object.fromEntries(Object.keys(b).map((k) => [k, (a[k] ?? 0) + b[k]]));
const textOf = (response) => response.content.filter((b) => b.type === "text").map((b) => b.text).join("");

export function costUsd(config, modelId, usage) {
  const m = config.models.find((x) => x.id === modelId);
  const perInput = m.input_per_mtok / 1e6;
  return (
    usage.input_tokens * perInput +
    usage.cache_creation_input_tokens * perInput * 1.25 +
    usage.cache_read_input_tokens * perInput * 0.1 +
    (usage.output_tokens * m.output_per_mtok) / 1e6
  );
}

async function create(client, config, model, messages, overrides = {}) {
  const spec = config.models.find((m) => m.id === model);
  const request = {
    model,
    max_tokens: 16000,
    system: [{ type: "text", text: config.system_prompt, cache_control: { type: "ephemeral" } }],
    messages,
    output_config: { effort: "medium", format: { type: "json_schema", schema: config.output_schema } },
    ...(spec.fallbacks ? { betas: [FALLBACK_BETA], fallbacks: "default" } : {}),
    ...overrides,
  };
  const response = await client.beta.messages.create(request);
  if (response.stop_reason === "refusal") throw new AssistantError("Claude declined to answer this question.");
  if (response.stop_reason === "max_tokens") throw new AssistantError("Claude's reply was cut off before it finished.");
  return response;
}

// Ask a question. `step(name, detail)` reports progress to the page.
export async function ask({ client, config, model, engine, question, step }) {
  const answer = { question, model, answerable: true, attempts: 0, usage: usageOf(), sql: "", error: "", failures: [] };
  const messages = [{ role: "user", content: question }];
  for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt++) {
    step("write", attempt === 1 ? "Claude is writing the SQL" : "Claude is fixing the SQL");
    const response = await create(client, config, model, messages);
    answer.attempts = attempt;
    answer.usage = addUsage(answer.usage, usageOf(response.usage));
    const draft = JSON.parse(textOf(response));
    Object.assign(answer, {
      answerable: draft.answerable, sql: draft.sql, title: draft.title, assumptions: draft.assumptions,
    });
    if (!draft.answerable) return answer;
    try {
      step("check", "Checking the query");
      answer.canonical = await engine.check(draft.sql);
      step("run", "Running it on the data");
      answer.result = await engine.run(answer.canonical);
      answer.error = "";
      return answer;
    } catch (e) {
      if (e instanceof QueryTimeout) throw e;
      if (!(e instanceof GuardError) && !e?.message) throw e;
      answer.error = e.message.trim();
      answer.failures.push({ sql: draft.sql, error: answer.error });
      // Append-only history: Claude's whole reply goes back unchanged, then the error.
      messages.push(
        { role: "assistant", content: response.content },
        { role: "user", content: `The app could not run that query: ${answer.error}\nFix the query and answer with the corrected JSON.` },
      );
    }
  }
  return answer;
}

export async function explain({ client, config, model, answer, maxRows = 25 }) {
  const { columns, rows } = answer.result;
  const body = rows.slice(0, maxRows).map((r) => r.join(",")).join("\n");
  const more = rows.length > maxRows ? `\n(first ${maxRows} of ${rows.length} rows)` : "";
  const prompt = `Question: ${answer.question}\nAssumptions: ${answer.assumptions}\nResult:\n${columns.join(",")}\n${body}${more}`;
  const response = await create(client, config, model, [{ role: "user", content: prompt }], {
    system: EXPLAIN_SYSTEM,
    max_tokens: 4000,
    output_config: { effort: "low" },
  });
  return { text: textOf(response).trim(), usage: usageOf(response.usage) };
}
