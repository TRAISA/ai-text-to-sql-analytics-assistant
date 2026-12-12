# How to explain this project

Notes for Raisa. Lead with trust: anyone can make a model write SQL; the work is making the
answers safe to show a business user.

- **Problem.** Business teams wait on BI developers for simple numbers. A text-to-SQL assistant
  could answer at once, but only if it uses the same definitions as the dashboards, can never
  change or leak data, and has measured accuracy. I built it on MapleCart, a synthetic store
  modelled on the client reporting work I do at Kolom.AI.

- **Approach.** A semantic layer (`semantic_layer.yaml`) holds the agreed definitions, such as
  revenue excluding cancellations and returns. The prompt is built from it plus the real schema
  and is cached. Claude returns structured JSON with the SQL and its assumptions. A guard built on
  DuckDB's own parser allows one SELECT over eight published tables, and the query runs on an
  in-memory copy with file and network access switched off. If it fails, the error goes back to
  Claude once. The whole app runs in the browser with DuckDB-WASM.

- **Key decision.** The project ships without an API key: testers bring their own, in a dialog,
  and pick the model. The key goes only from their browser to Anthropic, which a
  Content-Security-Policy enforces. That kept the demo free to host on Vercel and kept my key out
  of a public site. The trade-off is that I publish no accuracy figure; the evaluation harness is
  there for anyone to run.

- **Result.** Four reasonable ways to count 2026 sales differ by up to 7.8% ($1.79M against
  $1.93M), which is why the definitions go in the prompt. All 30 unsafe queries in the tests are
  refused, in Python and in the browser, with a plain reason. 37 evaluation questions, including
  3 the data cannot answer, score any model by comparing result rows, not SQL text.

- **What I'd improve.** Run the evaluation on each model and publish the results with cost per
  question; add follow-up questions with conversation history; and let the semantic layer drive
  a picker of approved metrics, so business users can see what the assistant knows.
