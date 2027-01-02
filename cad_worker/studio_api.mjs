/* 2 Jan 2027 (Muse queue item 5): the Studio's own feature-tree builder on the server, so an agent can make a part or
 * an assembly through /v1 (and MCP) and get the numbers the Studio shows for the same recipe. studio_build.mjs is a
 * verbatim copy of Idris-studio's kernel/build-worker.mjs (generated from the page's buildPart); its sha256 is pinned in
 * studio_build.sha256 and checked at load, so a copy that drifted is refused instead of giving other numbers.
 *
 * A part is the Studio's part JSON: {name, material, params: [{name, value}], features: [{id, type, p}]}.
 * An assembly is {params: [{name, value}], comps: [{name, part, t: [x,y,z] or expressions, rx, ry, rz}]}: the same
 * assembly parameters, position expressions and orientation the Studio applies (assyApplyParams / assyOrient). */
import fs from "node:fs";
import { createHash } from "node:crypto";

const here = new URL(".", import.meta.url);
let B = null;
export async function studioBuilder(R) {
  if (B) return B;
  const src = fs.readFileSync(new URL("studio_build.mjs", here));
  const want = fs.readFileSync(new URL("studio_build.sha256", here), "utf8").trim();
  const got = createHash("sha256").update(src).digest("hex");
  if (got !== want) throw new Error(`studio_build.mjs does not match its pinned sha256 (${got.slice(0, 12)} ≠ ${want.slice(0, 12)}): copy it again from Idris-studio kernel/build-worker.mjs`);
  if (typeof globalThis.location === "undefined") globalThis.location = { search: "" };
  const { makeBuilder } = await import(new URL("studio_build.mjs", here));
  B = makeBuilder(R, {});
  return B;
}

const clone = (x) => JSON.parse(JSON.stringify(x));
const stepRows = (part) => (part.features || []).map((f, i) => ({ step: i + 1, id: f.id, type: f.type, ok: !f.err, ...(f.err ? { error: String(f.err) } : {}), ...(f.note ? { note: String(f.note).slice(0, 400) } : {}) }));

/* one part, as the Studio builds it: volume from the kernel, mass = volume × the Studio's material table density */
export async function studioPart(R, partIn) {
  const Bd = await studioBuilder(R);
  if (!partIn || !Array.isArray(partIn.features) || !partIn.features.length) throw new Error("send `part` with a non-empty `features` list (the Studio feature tree)");
  const part = clone(partIn); part.material = part.material || "aluminium";
  const t0 = Date.now();
  const out = await Bd.buildPart(part);
  const body = out && out.body;
  const vol = body ? R.measureVolume(body) : null;
  /* the Studio's material rules that run before a build (a part of steel members or pipe is steel unless picked) */
  const f = part.features.filter((x) => !x.off);
  let material = part.material;
  if (!part.materialPicked && f.some((x) => x.type === "member" || x.type === "stair" || x.type === "piperoute" || x.type === "pipefit")) material = "steel";
  const rho = Bd.api.pmatRho(material);
  return { body, part, report: {
    volume_mm3: vol, mass_g: vol != null && rho != null ? vol / 1000 * rho : null, material: Bd.api.pmatName(material), density_g_cm3: rho,
    bounds: body ? body.boundingBox.bounds : null, steps: stepRows(part), failed_steps: stepRows(part).filter((s) => !s.ok).length,
    source: "Studio feature tree (Idris-studio kernel/build-worker.mjs), replicad/OpenCascade kernel on the server", ms: Date.now() - t0 } };
}

/* an assembly: parameters applied, every component built, oriented and placed as in the Studio; interference is the
 * OpenCascade common volume of every pair of placed solids (0.01 mm³ floor, as the Studio's check) */
export async function studioAssembly(R, asmIn) {
  const Bd = await studioBuilder(R);
  if (!asmIn || !Array.isArray(asmIn.comps) || !asmIn.comps.length) throw new Error("send `assembly` with a non-empty `comps` list");
  const a = { params: clone(asmIn.params || []), comps: asmIn.comps.map((c, i) => ({ cid: "c" + (i + 1), src: "part", name: String(c.name || (c.part && c.part.name) || "Component " + (i + 1)),
    part: clone(c.part), t: (Array.isArray(c.t) ? c.t : [0, 0, 0]).map((v) => (typeof v === "number" ? v : 0)), tExpr: Array.isArray(c.t) && c.t.some((v) => typeof v === "string") ? c.t.map((v) => (typeof v === "string" ? v : null)) : null,
    rx: +c.rx || 0, ry: +c.ry || 0, rz: +c.rz || 0 })) };
  a.comps.forEach((c) => { if (!c.tExpr) delete c.tExpr; if (!c.part || !Array.isArray(c.part.features)) throw new Error(`${c.name}: send its part (Studio feature tree)`); });
  const paramErrors = Bd.api.assyApplyParams(a);
  const comps = [];
  for (const c of a.comps) {
    const got = await studioPart(R, c.part);
    if (!got.body) { comps.push({ name: c.name, ok: false, error: "the part did not build", steps: got.report.steps }); continue; }
    let sh = Bd.api.assyOrient(got.body, c).translate(c.t);
    comps.push({ name: c.name, ok: true, shape: sh, t: c.t, r: [c.rx, c.ry, c.rz], volume_mm3: got.report.volume_mm3, mass_g: got.report.mass_g, material: got.report.material,
      bounds: sh.boundingBox.bounds, failed_steps: got.report.failed_steps, params_used: (c.part.params || []).filter((q) => q.by === "assembly").map((q) => q.name) });
  }
  const interference = [];
  const okc = comps.filter((c) => c.ok);
  for (let i = 0; i < okc.length; i++) for (let j = i + 1; j < okc.length; j++) {
    const A = okc[i], Bc = okc[j], ba = A.bounds, bb = Bc.bounds;
    if ([0, 1, 2].some((k) => ba[1][k] < bb[0][k] || bb[1][k] < ba[0][k])) continue;
    const v = R.measureVolume(A.shape.clone().intersect(Bc.shape.clone()));
    if (v > 0.01) interference.push({ a: A.name, b: Bc.name, volume_mm3: v });
  }
  /* the BOM: one row per name and part geometry, as the Studio groups it */
  const rows = new Map();
  for (const c of comps) { const key = c.name + "|" + JSON.stringify((a.comps.find((q) => q.name === c.name) || {}).part || {});
    const r = rows.get(key) || { name: c.name, qty: 0, material: c.material, mass_g: 0 }; r.qty++; r.mass_g += c.mass_g || 0; rows.set(key, r); }
  const total = comps.reduce((t, c) => t + (c.mass_g || 0), 0);
  return { comps, report: {
    params: a.params, param_errors: paramErrors,
    components: comps.map(({ shape, ...rest }) => rest), built: okc.length, of: comps.length,
    interference, interference_checked_pairs: okc.length * (okc.length - 1) / 2, total_mass_g: total,
    bom: [...rows.values()],
    source: "Studio assembly rules (assyApplyParams, assyOrient) and feature tree, OpenCascade common volume for interference" } };
}

/* STEP of a part or of every placed component of an assembly, in one file */
export async function studioStep(R, shapes) {
  const list = shapes.filter(Boolean);
  if (!list.length) throw new Error("nothing built to export");
  const one = list.length === 1 ? list[0] : R.makeCompound(list);
  const buf = Buffer.from(await one.blobSTEP().arrayBuffer());
  return { format: "step", base64: buf.toString("base64"), bytes: buf.length };
}
