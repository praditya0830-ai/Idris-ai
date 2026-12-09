/* Writes `cad_worker/schema.json`: the step schema the Python side puts in the recipe prompt when no worker is
 * configured. Run it after changing STEP_SCHEMA; `worker.test.mjs` fails while the two disagree, so the snapshot
 * cannot go stale in CI. */
import { writeFileSync } from "node:fs";
import { STEP_SCHEMA } from "../builder.mjs";

const out = new URL("../schema.json", import.meta.url);
writeFileSync(out, JSON.stringify(STEP_SCHEMA, null, 2) + "\n");
console.log("wrote", out.pathname);
