/* Post the three recipes to a running container and check the numbers it answers with.
 *
 *   node tests/container_check.mjs http://127.0.0.1:8080 dev
 *
 * No dependencies: `node:fs` and `fetch`, so the host runner does not need the image's node_modules.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const base = (process.argv[2] || "http://127.0.0.1:8080").replace(/\/+$/, "");
const token = process.argv[3] || "";
const recipes = JSON.parse(fs.readFileSync(path.join(here, "recipes.json"), "utf8"));

const headers = { "content-type": "application/json" };
if (token) headers["x-idris-token"] = token;

function fail(msg) {
  console.error(`FAIL: ${msg}`);
  process.exitCode = 1;
}

const health = await fetch(base + "/health", { headers });
const h = await health.json();
if (!h.ok || h.kernel !== "ready") fail(`health: ${JSON.stringify(h)}`);
else console.log(`health ok: kernel ${h.kernel} · ${h.kernel_name} · commit ${h.commit} · ${h.kernel_wasm_bytes} bytes of wasm`);

const caps = await fetch(base + "/capabilities", { headers }).then((r) => r.json());
if (!caps.build?.steps?.includes("revolve")) fail(`capabilities: ${JSON.stringify(caps).slice(0, 200)}`);
// Part 2a: the container must say it cuts, and which patterns it repeats holes with.
if (!["cut", "hole", "pattern", "wall"].every((op) => caps.build?.steps?.includes(op))) fail("capabilities: no cut/hole/pattern/wall");
if (JSON.stringify(caps.build?.operations?.pattern?.kinds) !== JSON.stringify(["circle", "linear", "corner"])) fail("capabilities: pattern kinds");

for (const r of recipes) {
  const t0 = Date.now();
  const res = await fetch(base + "/build", {
    method: "POST", headers,
    body: JSON.stringify({ steps: r.steps, measure: { sections: r.sections }, render: ["iso"],
      dfm: r.dfm ? r.dfm.ask : undefined }),
  });
  const body = await res.json();
  if (res.status !== 200) { fail(`${r.name}: HTTP ${res.status} ${body.error}`); continue; }
  const dv = Math.abs(body.volume - r.volume);
  if (dv > r.tolerance) fail(`${r.name}: volume ${body.volume}, expected ${r.volume} ± ${r.tolerance}`);
  const sec = body.sections && body.sections[Object.keys(r.sections)[0]];
  if (!sec || sec.state !== "measured") fail(`${r.name}: no measured section`);
  if (r.wall != null && (!sec.wall || Math.abs(sec.wall.value - r.wall) > 0.5)) fail(`${r.name}: wall ${JSON.stringify(sec.wall)}, expected ${r.wall}`);
  if (r.inner_diameter != null && Math.abs(sec.inner_diameter.value - r.inner_diameter) > 0.5) fail(`${r.name}: inner ${sec.inner_diameter.value}, expected ${r.inner_diameter}`);
  if (r.holes != null && (body.holes || []).length !== r.holes) fail(`${r.name}: ${(body.holes || []).length} holes, expected ${r.holes}`);
  // Part 3a: the container judges the built solid, not the recipe (a closed cavity is the first rule).
  if (r.dfm) {
    const c = ((body.dfm || {}).checks || [])[0];
    if (!c) fail(`${r.name}: no dfm verdict came back`);
    else if (c.status !== r.dfm.expect) fail(`${r.name}: dfm ${c.status}, expected ${r.dfm.expect} (${c.message})`);
    else console.log(`ok ${r.name}: dfm ${c.status} - ${String(c.message).slice(0, 90)}`);
  }
  // A diameter at a named height: a nozzle's throat and exit, the rounded outline of a filleted plate.
  for (const c of r.section_checks || []) {
    const got = (body.sections || {})[c.section];
    if (!got || got.state !== "measured") { fail(`${r.name}: section ${c.section} is ${got ? got.state : "missing"}`); continue; }
    const obs = (got[c.field] || {}).value;
    if (obs == null || Math.abs(obs - c.value) > (c.tol ?? 0.5)) {
      fail(`${r.name}: ${c.section} ${c.field} ${obs}, expected ${c.value} +- ${c.tol ?? 0.5}`);
    }
  }
  if (!body.png || !body.png.iso) fail(`${r.name}: no iso png`);
  else if (Buffer.from(body.png.iso, "base64").subarray(0, 8).toString("hex") !== "89504e470d0a1a0a") fail(`${r.name}: the iso render is not a PNG`);
  console.log(`ok ${r.name}: ${body.volume.toFixed(3)} mm3, section ${sec.outer_diameter.value.toFixed(2)} mm, ${Date.now() - t0} ms`);
}

const step = await fetch(base + "/step", { method: "POST", headers, body: JSON.stringify({ steps: recipes[0].steps }) }).then((r) => r.json());
if (!step.ok || !Buffer.from(step.base64, "base64").toString("utf8").includes("ISO-10303-21")) fail("no STEP file");

// An operation the kernel does not build answers by name, so a recipe is never half built and then measured.
const refused = await fetch(base + "/build", {
  method: "POST", headers,
  body: JSON.stringify({ steps: [...recipes[0].steps, { id: 99, type: "sweep", p: {} }] }),
});
const refusal = await refused.json();
if (refused.status !== 400) fail(`unsupported operation: HTTP ${refused.status}`);
else if (!/operation 'sweep' not supported by the server kernel/.test(refusal.error || "")) fail(`unsupported operation: ${refusal.error}`);

if (!process.exitCode) console.log("container check: all three recipes, their measurements, a render and a STEP file");
