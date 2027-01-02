#!/usr/bin/env node
/* IDRIS MCP server (stdio, JSON-RPC 2.0, Model Context Protocol) — Muse queue item 5, 2 Jan 2027.
 *
 * An agent (Claude Desktop, Claude Code, any MCP client) designs through IDRIS without clicking the Studio and without
 * writing CAD code: it sends the Studio's feature tree or an assembly recipe, and gets the kernel's numbers back. Every
 * tool is one call to the IDRIS API (/v1), so the numbers, the checks and the refusals are the API's, never the agent's.
 *
 *   IDRIS_API_URL   the solver, e.g. https://idris-ai-rwd6.onrender.com
 *   IDRIS_API_KEY   your personal IDRIS API key (the server keeps only its sha256)
 *
 * Config for a client:  {"command": "node", "args": ["/path/to/mcp/idris_mcp.mjs"],
 *                        "env": {"IDRIS_API_URL": "...", "IDRIS_API_KEY": "..."}}
 * No dependencies: node >= 18 (fetch). Messages are newline-delimited JSON on stdin/stdout; logs go to stderr. */
import fs from "node:fs";
import readline from "node:readline";

const API = String(process.env.IDRIS_API_URL || "").replace(/\/+$/, "");
const KEY = String(process.env.IDRIS_API_KEY || "");
const PROTOCOL = "2025-06-18";
const VERSION = "1.0.0";

const PART_SCHEMA = { type: "object", description: "The Studio part: {name, material, params: [{name, value}], features: [{id, type, p}]}. Feature types and fields are the Studio's (shape, hole, sketch, member, gear, …); a field may hold an expression of params.", properties: { name: { type: "string" }, material: { type: "string" }, params: { type: "array" }, features: { type: "array" } }, required: ["features"] };
const TOOLS = [
  { name: "idris_build_part", description: "Build one part from the Studio feature tree on the IDRIS kernel. Returns volume (mm³), mass (g, Studio material table), bounds, every step's result and, with step_path, writes the STEP file there. Change a parameter by sending the part again with the new value.",
    inputSchema: { type: "object", properties: { part: PART_SCHEMA, step_path: { type: "string", description: "optional: where to write the STEP file" } }, required: ["part"] } },
  { name: "idris_build_assembly", description: "Build an assembly: {params: [{name, value}], comps: [{name, part, t: [x, y, z] (numbers or expressions of params, e.g. \"-gap/2\"), rx, ry, rz}]}. Returns each component's placed volume and mass, the interference pairs (OpenCascade common volume), total mass and BOM; with step_path, one STEP file of all components.",
    inputSchema: { type: "object", properties: { assembly: { type: "object" }, step_path: { type: "string" } }, required: ["assembly"] } },
  { name: "idris_solve", description: "Run one IDRIS engineering solver (names from idris_capabilities, e.g. gear_iso6336, bearing_life, shaft_section). Returns the solver's own verdict; a number without a limit is not_judged, never pass.",
    inputSchema: { type: "object", properties: { tool: { type: "string" }, params: { type: "object" } }, required: ["tool"] } },
  { name: "idris_capabilities", description: "List the solvers the IDRIS API can run, with their inputs.", inputSchema: { type: "object", properties: {} } },
];

async function api(method, path, body) {
  if (!API) throw new Error("IDRIS_API_URL is not set");
  const headers = { "content-type": "application/json" };
  if (KEY) headers.authorization = "Bearer " + KEY;
  const r = await fetch(API + path, { method, headers, body: body ? JSON.stringify(body) : undefined });
  const text = await r.text(); let j; try { j = JSON.parse(text); } catch { j = { raw: text.slice(0, 500) }; }
  return { http: r.status, ...j };
}

function writeStep(reply, path) {
  const st = reply && reply.data && reply.data.step;
  if (!st || !path) return null;
  fs.writeFileSync(path, Buffer.from(st.base64, "base64"));
  delete reply.data.step;
  return { path, bytes: st.bytes };
}

async function callTool(name, args) {
  args = args || {};
  if (name === "idris_build_part") { const r = await api("POST", "/v1/cad/part", { part: args.part, ...(args.step_path ? { export: "step" } : {}) }); const f = writeStep(r, args.step_path); if (f) r.step_file = f; return r; }
  if (name === "idris_build_assembly") { const r = await api("POST", "/v1/cad/assembly", { assembly: args.assembly, ...(args.step_path ? { export: "step" } : {}) }); const f = writeStep(r, args.step_path); if (f) r.step_file = f; return r; }
  if (name === "idris_solve") return api("POST", "/v1/solve/" + encodeURIComponent(String(args.tool || "")), args.params || {});
  if (name === "idris_capabilities") return api("GET", "/v1/capabilities");
  throw Object.assign(new Error(`unknown tool ${name}`), { code: -32602 });
}

const send = (msg) => process.stdout.write(JSON.stringify(msg) + "\n");
const rl = readline.createInterface({ input: process.stdin });
const pending = new Set();
rl.on("line", (line) => { const job = handle(line); pending.add(job); job.finally(() => pending.delete(job)); });
async function handle(line) {
  if (!line.trim()) return;
  let msg; try { msg = JSON.parse(line); } catch { return send({ jsonrpc: "2.0", id: null, error: { code: -32700, message: "parse error" } }); }
  const { id, method, params } = msg;
  const reply = (result) => { if (id !== undefined && id !== null) send({ jsonrpc: "2.0", id, result }); };
  const fail = (code, message) => { if (id !== undefined && id !== null) send({ jsonrpc: "2.0", id, error: { code, message } }); };
  try {
    if (method === "initialize") return reply({ protocolVersion: (params && params.protocolVersion) || PROTOCOL, capabilities: { tools: { listChanged: false } }, serverInfo: { name: "idris", version: VERSION },
      instructions: "IDRIS builds parts and assemblies on its own CAD kernel and judges them with its solvers. Numbers come from the kernel and solvers; a built model is not a pass." });
    if (method === "notifications/initialized" || method === "initialized") return;
    if (method === "ping") return reply({});
    if (method === "tools/list") return reply({ tools: TOOLS });
    if (method === "tools/call") {
      const out = await callTool(params && params.name, params && params.arguments);
      const bad = out.http >= 400 || out.status === "fail" || out.status === "unavailable";
      return reply({ content: [{ type: "text", text: JSON.stringify(out) }], structuredContent: out, isError: bad });
    }
    return fail(-32601, `method not found: ${method}`);
  } catch (e) { return fail(e.code || -32603, String((e && e.message) || e)); }
}
/* stdin closed: answer what is still running, then leave */
rl.on("close", async () => { await Promise.allSettled([...pending]); process.exit(0); });
