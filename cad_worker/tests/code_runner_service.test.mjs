/* The two services together: the worker asks the isolated runner to build a code part, imports the STEP and does
 * the measuring itself. Also the one-time ticket, and the honest refusal when no runner is configured.
 */
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import http from "node:http";

let runnerBase, workerBase, workerServer, post, metadataServer;

before(async () => {
  // The worker authenticates to the runner with its Cloud Run ID token (Part 1, 6 Dec 2026). Here the metadata
  // server is a stub and the test runner, like the real one, never reads the token: Cloud Run IAM is what checks
  // it in the deployed pair. The strict side of that is `runner_identity.test.mjs`.
  metadataServer = http.createServer((req, res) => {
    if (req.headers["metadata-flavor"] !== "Google") { res.writeHead(403); return res.end(); }
    res.writeHead(200, { "content-type": "text/plain" });
    res.end("test-identity-token.payload.signature");
  });
  await new Promise((r) => metadataServer.listen(0, "127.0.0.1", r));
  process.env.IDRIS_METADATA_HOST = "http://127.0.0.1:" + metadataServer.address().port;

  const runner = await import("../runner_server.mjs");
  await new Promise((r) => runner.server.listen(0, "127.0.0.1", r));
  runnerBase = "http://127.0.0.1:" + runner.server.address().port;

  process.env.IDRIS_CODE_RUNNER_URL = runnerBase;
  process.env.IDRIS_CAD_WORKER_NO_LISTEN = "1";
  const mod = await import("../server.mjs");
  workerServer = mod.server;
  await mod.initKernel();
  await new Promise((r) => workerServer.listen(0, "127.0.0.1", r));
  workerBase = "http://127.0.0.1:" + workerServer.address().port;
  post = (path, body, headers = {}) => fetch(workerBase + path, {
    method: "POST", headers: { "content-type": "application/json", ...headers }, body: JSON.stringify(body),
  }).then(async (r) => ({ status: r.status, body: await r.json() }));
});

after(async () => {
  await new Promise((r) => workerServer.close(r));
  const runner = await import("../runner_server.mjs");
  await new Promise((r) => runner.server.close(r));
  await new Promise((r) => metadataServer.close(r));
});

test("a code part runs in the runner and is measured by the worker", async () => {
  const got = await post("/code", { code: "return R.makeBaseBox(40, 60, 3);", measure: {}, render: ["iso"] });
  assert.equal(got.status, 200);
  assert.equal(got.body.state, "ok", got.body.error);
  assert.ok(Math.abs(got.body.volume - 7200) < 1, String(got.body.volume));
  assert.deepEqual(got.body.bounds.map((p) => p.map(Math.round)), [[-20, -30, 0], [20, 30, 3]]);
  assert.match(got.body.source, /isolated runner/);
  assert.ok(got.body.png.iso, "the worker renders the code part");
});

test("the code's own numbers are the worker's measurement, not the runner's word", async () => {
  const got = await post("/code", { code: "return R.makeBaseBox(10, 10, 10);" });
  assert.equal(got.body.state, "ok");
  assert.equal(Math.round(got.body.volume), 1000);
  assert.match(String(got.body.source), /measured and rendered by the worker/);
});

test("a refused verdict comes back as a failed state with its reason", async () => {
  const got = await post("/code", { code: "const F = R.makeBaseBox.constructor; let p=null; try{p=F('return process')()}catch(e){}; if(p){return R.makeBaseBox(1,1,1)}; throw new Error('no process');" });
  assert.equal(got.body.state, "failed");
  assert.match(String(got.body.error), /no process/);
});

test("the runner refuses a second use of the same one-time ticket", async () => {
  const ticket = "abcdefghijklmnop123456";
  const send = () => fetch(runnerBase + "/code", {
    method: "POST",
    headers: { "content-type": "application/json", "x-idris-ticket": ticket },
    body: JSON.stringify({ code: "return R.makeBaseBox(1, 1, 1);" }),
  }).then(async (r) => ({ status: r.status, body: await r.json() }));
  const first = await send();
  assert.equal(first.status, 200, JSON.stringify(first.body));
  const second = await send();
  assert.equal(second.status, 401);
  assert.match(second.body.error, /already used/);
});

test("a request with no ticket is refused", async () => {
  const r = await fetch(runnerBase + "/code", {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ code: "1" }),
  });
  assert.equal(r.status, 401);
});

test("with no runner configured the worker refuses instead of running the code itself", async () => {
  const keep = process.env.IDRIS_CODE_RUNNER_URL;
  process.env.IDRIS_CODE_RUNNER_URL = "";
  try {
    const got = await post("/code", { code: "return R.makeBaseBox(1, 1, 1);" });
    assert.equal(got.body.state, "failed");
    assert.match(String(got.body.error), /not configured/);
  } finally {
    process.env.IDRIS_CODE_RUNNER_URL = keep;
  }
});

test("capabilities say whether the isolated runner is configured, and name the boundary", async () => {
  const c = await fetch(workerBase + "/capabilities").then((r) => r.json());
  assert.equal(c.code.isolation.configured, true);
  assert.equal(c.code.isolation.service, "idris-code-runner");
  assert.match(c.code.isolation.boundary, /no secret, no role, all egress blocked/);
  // Part 1 of 6 Dec 2026: ingress is `all` and the lock is Cloud Run IAM, so the boundary must say which
  assert.match(c.code.isolation.identity, /ID token/);
  assert.match(c.code.isolation.ingress, /no-allow-unauthenticated/);
  assert.match(c.code.isolation.measured_by, /this worker/);
});
