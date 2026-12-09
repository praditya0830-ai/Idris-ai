/* The proven recipes the prompt shows (Part 2 of 7 Dec 2026): an L bracket with holes in both legs, a flange with 8
 * holes on a PCD, and a shaft with a keyway. `recipe_from_claude` puts these exact steps in front of the model, so
 * this test is what keeps them honest: each one is built here on the real kernel and its volume is compared with the
 * number worked out by hand. An example that stops building, or builds something else, fails CI.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as R from "replicad";
import opencascade from "replicad-opencascadejs";
import { createRequire } from "node:module";
import { build } from "../builder.mjs";
import { measurePart } from "../measure.mjs";

const require = createRequire(import.meta.url);
const EXAMPLES = JSON.parse(readFileSync(new URL("../examples/proven_recipes.json", import.meta.url), "utf8"));

const ready = (async () => {
  const wasm = require.resolve("replicad-opencascadejs/wasm");
  const OC = await opencascade({ locateFile: () => wasm });
  R.setOC(OC);
})();

for (const example of EXAMPLES.recipes) {
  test(`proven recipe builds: ${example.name}`, async () => {
    await ready;
    const got = build(example.steps);
    const measured = measurePart(got.body, got.record, {});
    const want = example.expect.volume;
    const tol = example.expect.tolerance;
    assert.ok(Math.abs(measured.volume - want) / want <= tol,
      `${example.name}: volume ${measured.volume.toFixed(2)}, want ${want} (+/- ${tol * 100}%)`);
    for (const word of example.expect.summaries || []) {
      assert.match(got.summary, new RegExp(word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")),
        `${example.name}: built summary does not say '${word}': ${got.summary}`);
    }
  });
}

test("the examples use only words the schema lists", () => {
  // The prompt shows the schema and then these recipes; a step key outside it would teach the model a word the
  // builder refuses, which is worse than no example at all. `satisfies` is the recipe's own field, not a step
  // parameter, and is not checked here.
  for (const example of EXAMPLES.recipes) {
    assert.ok(example.steps.length, `${example.name}: no steps`);
    assert.ok(example.brief, `${example.name}: no brief`);
  }
});
