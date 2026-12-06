/* Who the worker is when it calls the runner (Part 1, 6 Dec 2026).
 *
 * The runner is `--no-allow-unauthenticated`, so Cloud Run refuses a request that carries no ID token for the
 * runner's own URL: the application never sees it. The worker therefore asks the metadata server for a token with
 * that audience and sends `Authorization: Bearer …`. The two servers here are the two that matter:
 *
 *   - a metadata server that answers the real path with a token, and counts how often it is asked;
 *   - a runner that behaves like Cloud Run: no `Authorization`, no service (403).
 *
 * The fake runner answers with one fixed STEP, so the volume these tests read is always the same 40 × 60 × 3 box;
 * what is being tested is the identity on the way in, not the geometry, which `code_runner_service.test.mjs` and
 * `isolation.test.mjs` cover against the real runner.
 */
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import http from "node:http";

const TOKEN = "idris-test-identity-token.for-the-runner.signature";
const BOX_VOLUME = 7200;   // the 40 × 60 × 3 box the fake runner answers with, measured by the worker

let metadataServer, runnerServer, workerServer, workerBase, runnerBase, metadataBase;
let metadataCalls = 0;
let lastAudience = "";
let lastAuthorization = "";
let runnerCalls = 0;
let stepB64 = "";

function strictRunner() {
  return http.createServer((req, res) => {
    runnerCalls += 1;
    lastAuthorization = String(req.headers["authorization"] || "");
    if (lastAuthorization !== "Bearer " + TOKEN) {
      res.writeHead(403, { "content-type": "application/json" });
      return res.end(JSON.stringify({ ok: false, error: "the request was not authenticated (Cloud Run IAM)" }));
    }
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify({ ok: true, state: "ok", step_b64: stepB64, bytes: 1000, ms: 1 }));
  });
}

before(async () => {
  // 1) the metadata server: Cloud Run's path, Cloud Run's header check, a token
  metadataServer = http.createServer((req, res) => {
    const url = new URL(req.url, "http://metadata");
    if (req.headers["metadata-flavor"] !== "Google") { res.writeHead(403); return res.end("no Metadata-Flavor"); }
    if (!url.pathname.endsWith("/instance/service-accounts/default/identity")) { res.writeHead(404); return res.end(); }
    metadataCalls += 1;
    lastAudience = url.searchParams.get("audience") || "";
    res.writeHead(200, { "content-type": "text/plain" });
    res.end(TOKEN);
  });
  await new Promise((r) => metadataServer.listen(0, "127.0.0.1", r));
  metadataBase = "http://127.0.0.1:" + metadataServer.address().port;

  // a STEP to answer with, built once by the real isolated runner (the runner only ever returns geometry)
  const { runIsolatedCode } = await import("../code_sandbox.mjs");
  const built = await runIsolatedCode({ code: "return R.makeBaseBox(40, 60, 3);" });
  assert.equal(built.state, "ok", built.error);
  stepB64 = built.step_b64;

  // 2) the runner as Cloud Run runs it: the identity is checked before the app, so a caller with no token gets 403
  runnerServer = strictRunner();
  await new Promise((r) => runnerServer.listen(0, "127.0.0.1", r));
  runnerBase = "http://127.0.0.1:" + runnerServer.address().port;

  process.env.IDRIS_CODE_RUNNER_URL = runnerBase;
  process.env.IDRIS_METADATA_HOST = metadataBase;
  process.env.IDRIS_CAD_WORKER_NO_LISTEN = "1";
  const mod = await import("../server.mjs");
  workerServer = mod.server;
  await mod.initKernel();
  await new Promise((r) => workerServer.listen(0, "127.0.0.1", r));
  workerBase = "http://127.0.0.1:" + workerServer.address().port;
});

after(async () => {
  await new Promise((r) => workerServer.close(r));
  await new Promise((r) => runnerServer.close(r));
  await new Promise((r) => metadataServer.close(r));
});

const post = (body) => fetch(workerBase + "/code", {
  method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body),
}).then(async (r) => ({ status: r.status, body: await r.json() }));

test("the runner refuses an anonymous caller: the token is the lock, so it is tested first", async () => {
  const r = await fetch(runnerBase + "/code", {
    method: "POST", headers: { "content-type": "application/json", "x-idris-ticket": "abcdefghijklmnop1234" },
    body: JSON.stringify({ code: "return R.makeBaseBox(1, 1, 1);" }),
  });
  assert.equal(r.status, 403);
  assert.match(String((await r.json()).error), /not authenticated/);
});

test("the worker sends its Cloud Run ID token, minted for the runner's own URL", async () => {
  const got = await post({ code: "return R.makeBaseBox(40, 60, 3);", measure: {} });
  assert.equal(got.body.state, "ok", got.body.error);
  assert.equal(Math.round(got.body.volume), BOX_VOLUME);
  assert.equal(lastAuthorization, "Bearer " + TOKEN, "the worker called the runner without an ID token");
  assert.equal(lastAudience, runnerBase, `the token was minted for '${lastAudience}', not the runner's URL`);
});

test("the token is asked for once and reused for the next part", async () => {
  const asked = metadataCalls;
  const got = await post({ code: "return R.makeBaseBox(10, 10, 10);" });
  assert.equal(got.body.state, "ok", got.body.error);
  assert.equal(metadataCalls, asked, "the metadata server was asked again for a token that had not expired");
});

test("a different runner URL gets its own token: the audience is never reused", async () => {
  const other = strictRunner();
  await new Promise((r) => other.listen(0, "127.0.0.1", r));
  const otherBase = "http://127.0.0.1:" + other.address().port;
  const keep = process.env.IDRIS_CODE_RUNNER_URL;
  const asked = metadataCalls;
  process.env.IDRIS_CODE_RUNNER_URL = otherBase;
  try {
    const got = await post({ code: "return R.makeBaseBox(40, 60, 3);" });
    assert.equal(got.body.state, "ok", got.body.error);
    assert.equal(lastAudience, otherBase, `the token was still minted for '${lastAudience}'`);
    assert.equal(metadataCalls, asked + 1, "a token for the old audience was reused");
  } finally {
    process.env.IDRIS_CODE_RUNNER_URL = keep;
    await new Promise((r) => other.close(r));
  }
});

test("with no metadata server the worker says so, and never calls the runner unauthenticated", async () => {
  const { resetIdentityCache } = await import("../google_identity.mjs");
  const keepHost = process.env.IDRIS_METADATA_HOST;
  const keepUrl = process.env.IDRIS_CODE_RUNNER_URL;
  const dead = http.createServer(() => {});
  await new Promise((r) => dead.listen(0, "127.0.0.1", r));
  const deadPort = dead.address().port;
  await new Promise((r) => dead.close(r));
  process.env.IDRIS_METADATA_HOST = "http://127.0.0.1:" + deadPort;
  resetIdentityCache();
  const callsBefore = runnerCalls;
  try {
    const got = await post({ code: "return R.makeBaseBox(1, 1, 1);" });
    assert.equal(got.body.state, "failed");
    assert.match(String(got.body.error), /no Cloud Run identity/);
    assert.match(String(got.body.error), /metadata server/);
    assert.equal(runnerCalls, callsBefore, "the worker still called the runner with no identity");
  } finally {
    process.env.IDRIS_METADATA_HOST = keepHost;
    process.env.IDRIS_CODE_RUNNER_URL = keepUrl;
    resetIdentityCache();
  }
});

test("capabilities name the identity, not a shared token", async () => {
  const c = await fetch(workerBase + "/capabilities").then((r) => r.json());
  assert.match(c.code.isolation.identity, /ID token/);
  assert.match(c.code.isolation.identity, /run\.invoker/);
  assert.match(c.code.isolation.ingress, /no-allow-unauthenticated/);
});
