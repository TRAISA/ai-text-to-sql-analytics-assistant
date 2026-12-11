// The data engine: DuckDB-WASM in the browser, set up like src/text_to_sql/db.py and guard.py.
// The eight tables are copied into memory, then file and network access are switched off and the
// settings locked, so even a query that slipped past the guard could not reach anything else.
import * as duckdb from "https://cdn.jsdelivr.net/npm/@duckdb/duckdb-wasm@1.32.0/+esm";

export class GuardError extends Error {}
export class QueryTimeout extends Error {}

export async function createEngine(config, baseUrl) {
  const bundle = await duckdb.selectBundle(duckdb.getJsDelivrBundles());
  const workerUrl = URL.createObjectURL(
    new Blob([`importScripts("${bundle.mainWorker}");`], { type: "text/javascript" }),
  );
  const worker = new Worker(workerUrl);
  const db = new duckdb.AsyncDuckDB(new duckdb.VoidLogger(), worker);
  await db.instantiate(bundle.mainModule, bundle.pthreadWorker);
  URL.revokeObjectURL(workerUrl);
  const conn = await db.connect();
  for (const table of config.tables) {
    const file = `${table}.parquet`;
    const url = new URL(`data/${file}`, baseUrl).href;
    await db.registerFileURL(file, url, duckdb.DuckDBDataProtocol.HTTP, false);
    await conn.query(`CREATE TABLE ${table} AS SELECT * FROM '${file}'`);
    await db.dropFile(file);
  }
  // Load the JSON extension (used by the guard) now: once external access is off, it cannot be fetched.
  await conn.query("SELECT json_serialize_sql('SELECT 1'), to_json(1)");
  await conn.query("SET enable_external_access = false");
  await conn.query("SET lock_configuration = true");
  const version = (await conn.query("SELECT version() AS v")).getChild("v").get(0);
  return new Engine(db, conn, config.guard, version);
}

function* nodes(tree) {
  if (Array.isArray(tree)) {
    for (const item of tree) yield* nodes(item);
  } else if (tree && typeof tree === "object") {
    yield tree;
    for (const value of Object.values(tree)) yield* nodes(value);
  }
}

class Engine {
  constructor(db, conn, rules, version) {
    this.db = db;
    this.conn = conn;
    this.rules = rules;
    this.version = version;
    this.dead = false;
  }

  async scalar(sql, param) {
    const stmt = await this.conn.prepare(sql);
    try {
      return (await stmt.query(param)).getChildAt(0).get(0);
    } finally {
      await stmt.close();
    }
  }

  // Same rules as guard.py. Returns the canonical SQL to run, or throws GuardError.
  async check(sql) {
    if (!sql || !sql.trim()) throw new GuardError("The query is empty.");
    const serialized = await this.scalar("SELECT json_serialize_sql(?::VARCHAR)", sql);
    const parsed = JSON.parse(serialized);
    if (parsed.error) {
      if ((parsed.error_message || "").includes("Only SELECT statements")) {
        throw new GuardError("Only SELECT queries may run; this statement would change something.");
      }
      throw new GuardError(`The query is not valid SQL: ${parsed.error_message}`);
    }
    if (parsed.statements.length !== 1) throw new GuardError("Only one statement may run at a time.");
    const all = [...nodes(parsed.statements[0])];
    const cteNames = new Set();
    for (const node of all) {
      for (const entry of node.cte_map?.map ?? []) cteNames.add(entry.key.toLowerCase());
    }
    const allowed = new Set(this.rules.allowed_tables);
    for (const node of all) {
      if (node.type === "TABLE_FUNCTION") {
        const name = node.function?.function_name ?? "a table function";
        throw new GuardError(`Table functions such as ${name}() are not allowed.`);
      }
      if (node.type === "BASE_TABLE") {
        const table = (node.table_name || "").toLowerCase();
        if (node.schema_name || node.catalog_name) {
          throw new GuardError(`Only the published tables may be read, not ${table}.`);
        }
        if (!allowed.has(table) && !cteNames.has(table)) {
          throw new GuardError(`Unknown table '${table}'. Only the published tables may be read.`);
        }
      }
      if (node.class === "FUNCTION") {
        const name = (node.function_name || "").toLowerCase();
        if (this.rules.blocked_function_prefixes.some((p) => name.startsWith(p))) {
          throw new GuardError(`The function ${name}() is not allowed.`);
        }
      }
    }
    return this.scalar("SELECT json_deserialize_sql(?::JSON)", serialized);
  }

  // Run canonical SQL with the row cap and time limit. Values come back through to_json, so
  // decimals and big integers arrive as plain numbers and dates as ISO strings.
  async run(canonical) {
    const limit = this.rules.max_rows + 1;
    const work = (async () => {
      const shape = await this.conn.query(`SELECT * FROM (${canonical}) AS answer LIMIT 0`);
      const columns = shape.schema.fields.map((f) => f.name);
      const result = await this.conn.query(
        `SELECT to_json(answer)::VARCHAR AS r FROM (${canonical}) AS answer LIMIT ${limit}`,
      );
      const rows = result.toArray().map((row) => Object.values(JSON.parse(row.r)));
      return { columns, rows: rows.slice(0, this.rules.max_rows), truncated: rows.length > this.rules.max_rows };
    })();
    let timer;
    const timeout = new Promise((_, reject) => {
      timer = setTimeout(() => reject(new QueryTimeout(
        `the query took longer than ${this.rules.timeout_s} seconds`)), this.rules.timeout_s * 1000);
    });
    try {
      return await Promise.race([work, timeout]);
    } catch (e) {
      if (e instanceof QueryTimeout) {
        this.dead = true; // the worker may still be busy: the app starts a fresh engine
        await this.db.terminate();
      }
      throw e;
    } finally {
      clearTimeout(timer);
    }
  }
}
