/* `idris-code-runner`: the separate service a code part is executed in (Part 1, 6 Dec 2026).
 *
 * The worker asks this service to run one replicad part; this service returns the STEP geometry and nothing else.
 * It never measures, never renders, never sees a contract and cannot say a part passed: the worker imports the
 * STEP and judges it with the same kernel and the same contract as a feature recipe.
 *
 * How it is kept small, in the order's terms:
 *   - no secret and no environment of its own: the only variable read is PORT, which Cloud Run sets (a test
 *     is started by the test in-process, on its own port);
 *   - the Cloud Run service account has no role;
 *   - the service is `--no-allow-unauthenticated`, so Cloud Run refuses a request that does not carry an ID token
 *     for this service's URL. The worker calls it with its own identity (`roles/run.invoker` is the only grant),
 *     not with a token of its own, and defers that check entirely: this file never reads `Authorization`;
 *   - egress is blocked at the service (VPC egress all-traffic, no NAT), so even a kernel bug cannot call out.
 *
 * On top of that, every request carries a replay hint (`x-idris-ticket`): a random value the worker makes per
 * request. This process remembers the tickets it has seen and refuses a second use, so a replay that lands on the
 * same instance is stopped. It is a hint, not the authentication and not a single-use token: a second instance has
 * its own memory, and the runner cannot verify an identity it never sees. Cloud Run IAM authenticates the caller
 * before the request arrives.
 *
 * Routes: GET /health, POST /code {code, params, timeout_s}, both JSON.
 */
import http from "node:http";
import { pathToFileURL } from "node:url";
import { runIsolatedCode } from "./code_sandbox.mjs";

const PORT = Number(process.env.PORT || 8080);         // the only variable this service reads, and Cloud Run sets it
const MAX_BODY = 256 * 1024;
const MAX_RUNNING = 2;
const TICKET_TTL_MS = 5 * 60 * 1000;
const COMMIT = "idris-code-runner";                     // a label, never a credential

let running = 0;
const seen = new Map();                                 // ticket -> first use (ms)

function json(res, code, obj) {
  const body = Buffer.from(JSON.stringify(obj));
  res.writeHead(code, { "content-type": "application/json; charset=utf-8", "content-length": body.length });
  res.end(body);
}

function body(req) {
  return new Promise((resolve, reject) => {
    let size = 0;
    const parts = [];
    req.on("data", (c) => {
      size += c.length;
      if (size > MAX_BODY) { reject(new Error(`body over ${MAX_BODY} bytes`)); req.destroy(); return; }
      parts.push(c);
    });
    req.on("end", () => resolve(Buffer.concat(parts)));
    req.on("error", reject);
  });
}

function ticketUsed(ticket) {
  const now = Date.now();
  for (const [key, at] of seen) if (now - at > TICKET_TTL_MS) seen.delete(key);
  if (!ticket || !/^[A-Za-z0-9_-]{16,128}$/.test(ticket)) return "missing or malformed one-time ticket";
  if (seen.has(ticket)) return "this one-time ticket was already used";
  seen.set(ticket, now);
  return null;
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url || "/", "http://runner");
  try {
    if (req.method === "GET" && url.pathname === "/health") {
      return json(res, 200, { ok: true, service: "idris-code-runner", commit: COMMIT, running });
    }
    if (req.method !== "POST" || url.pathname !== "/code") {
      return json(res, 404, { ok: false, error: "GET /health, POST /code" });
    }
    const bad = ticketUsed(String(req.headers["x-idris-ticket"] || ""));
    if (bad) return json(res, 401, { ok: false, error: bad });
    if (running >= MAX_RUNNING) {
      return json(res, 429, { ok: false, error: `the runner is busy (${running} parts); try again` });
    }
    let data = {};
    try { data = JSON.parse((await body(req)).toString("utf8") || "{}"); }
    catch (e) { return json(res, 400, { ok: false, error: "the request is not JSON" }); }
    if (!String(data.code || "").trim()) return json(res, 400, { ok: false, error: "send `code`" });
    running += 1;
    try {
      const got = await runIsolatedCode({
        code: data.code, params: data.params,
        timeoutMs: data.timeout_s ? Number(data.timeout_s) * 1000 : 60000,
      });
      const { state, step_b64, bytes, ms, error } = got;
      return json(res, 200, {
        ok: state === "ok", state, step_b64: step_b64 || null, bytes: bytes || 0, ms: ms || 0,
        error: error || null, ran_in: "idris-code-runner (isolated process, no network, no fs, no secrets)",
        commit: COMMIT,
      });
    } finally {
      running -= 1;
    }
  } catch (e) {
    return json(res, 400, { ok: false, error: String((e && e.message) || e).slice(0, 300) });
  }
});

// Started as a service (`node runner_server.mjs`) it listens; imported by a test, the test owns the listener.
const started = process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href;
if (started) {
  server.listen(PORT, "0.0.0.0", () => {
    console.log(`idris-code-runner on :${PORT} — one isolated process per part`);
  });
}

export { server };
