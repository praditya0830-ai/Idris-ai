/* Builder tier 1b (13 Dec 2026): the draft angle, ported from the Studio's `draft` step (index.html, the
 * `ft.type === 'draft'` branch: `sh.draft(pull * ang, (ff) => ff.inPlane(pl, c), 'XY')`).
 *
 * The numbers are worked out by hand and the same solid is built independently, with a loft between the neutral face
 * and the opened face, not with the step under test. A 40 x 20 x 10 block drafted 5 deg is a frustum, and a
 * prismatoid between the two rectangles is exact for that shape:
 *
 *   V = h/6 * (A_bottom + A_top + 4*A_middle)
 *
 * Each drafted face takes a wedge of h * (h * tan 5) / 2 along its whole width, so one 20 mm face takes
 * 10 * 10 * tan 5 / 2 * 20 = 87.49 mm3. Drafting the X pair takes two of them, the Y pair takes the other two.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { build, kernel as R } from '../builder.mjs';
process.env.IDRIS_CAD_WORKER_NO_LISTEN = '1';
const { initKernel } = await import('../server.mjs');

const vol = (b) => R.measureVolume(b);
const t5 = Math.tan((5 * Math.PI) / 180);
const prismatoid = (a0, b0, a1, b1, h) => (h / 6) * (a0 * b0 + a1 * b1 + 4 * ((a0 + a1) / 2) * ((b0 + b1) / 2));
const WEDGE20 = ((10 * 10 * t5) / 2) * 20;    // one 5 deg face across the 20 mm side, hand: 87.49 mm3
const WEDGE40 = ((10 * 10 * t5) / 2) * 40;    // one 5 deg face across the 40 mm side, hand: 174.98 mm3

test('a draft on all four sides opens a block into a frustum the hand formula gives', async () => {
  await initKernel();
  const got = build([
    { type: 'sketch', p: { shape: 'rect', w: 40, h: 20 } },
    { type: 'push', p: { depth: 10 } },
    { type: 'draft', p: { angle: 5 } },
  ]);
  const want = prismatoid(40, 20, 40 - 20 * t5, 20 - 20 * t5, 10);
  assert.ok(Math.abs(vol(got.body) - want) < 1e-6, `volume ${vol(got.body)} vs hand ${want}`);
  // the same solid, built without the draft step: a loft from the bottom face to the opened top face
  const legacy = R.drawRectangle(40 - 20 * t5, 20 - 20 * t5).translate(20 - 10 * t5, 10 - 10 * t5).sketchOnPlane('XY', 10)
    .loftWith(R.drawRectangle(40, 20).translate(20, 10).sketchOnPlane('XY', 0));
  assert.ok(Math.abs(vol(got.body) - vol(legacy)) / vol(legacy) <= 1e-6, `volume ${vol(got.body)} vs ${vol(legacy)}`);
  assert.equal(got.record.drafts.length, 1);
  assert.equal(got.record.drafts[0].faces, 4);
  assert.ok(Math.abs(got.record.drafts[0].removed - (8000 - want)) < 1e-6);
});

test('a draft on the X pair opens the two X faces and leaves the Y size alone', async () => {
  await initKernel();
  const got = build([
    { type: 'sketch', p: { shape: 'rect', w: 40, h: 20 } },
    { type: 'push', p: { depth: 10 } },
    { type: 'draft', p: { angle: 5, sides: 'X' } },
  ]);
  assert.ok(Math.abs(vol(got.body) - (8000 - 2 * WEDGE20)) < 1e-6, `volume ${vol(got.body)}`);
  assert.ok(Math.abs(vol(got.body) - prismatoid(40, 20, 40 - 20 * t5, 20, 10)) < 1e-6);
  assert.equal(got.record.drafts[0].faces, 2);
});

test('a draft on the Y pair opens the two Y faces, which the kernel finds at the XZ plane\'s own offset', async () => {
  await initKernel();
  const got = build([
    { type: 'sketch', p: { shape: 'rect', w: 40, h: 20 } },
    { type: 'push', p: { depth: 10 } },
    { type: 'draft', p: { angle: 5, sides: 'Y' } },
  ]);
  assert.ok(Math.abs(vol(got.body) - (8000 - 2 * WEDGE40)) < 1e-6, `volume ${vol(got.body)}`);
  assert.ok(Math.abs(vol(got.body) - prismatoid(40, 20, 40, 20 - 20 * t5, 10)) < 1e-6);
  assert.equal(got.record.drafts[0].faces, 2);
});

test('a top-neutral draft keeps the top face and opens the sides downward', async () => {
  await initKernel();
  const got = build([
    { type: 'sketch', p: { shape: 'rect', w: 40, h: 20 } },
    { type: 'push', p: { depth: 10 } },
    { type: 'draft', p: { angle: 5, neutral: 'top' } },
  ]);
  const want = prismatoid(40, 20, 40 - 20 * t5, 20 - 20 * t5, 10);
  assert.ok(Math.abs(vol(got.body) - want) < 1e-6, `volume ${vol(got.body)} vs hand ${want}`);
  // the neutral face stays where it was: the top of the block is still at z = 10
  assert.ok(Math.abs(got.body.boundingBox.bounds[1][2] - 10) < 1e-6);
});

test('a draft angle outside 0..45 deg is refused by name', async () => {
  await initKernel();
  assert.throws(() => build([
    { type: 'sketch', p: { shape: 'rect', w: 40, h: 20 } },
    { type: 'push', p: { depth: 10 } },
    { type: 'draft', p: { angle: 60 } },
  ]), /above 0 and at most 45/);
  assert.throws(() => build([
    { type: 'sketch', p: { shape: 'rect', w: 40, h: 20 } },
    { type: 'push', p: { depth: 10 } },
    { type: 'draft', p: { angle: 5, sides: 'Z' } },
  ]), /not one this worker drafts/);
});

test('a draft with no body says what is missing', async () => {
  await initKernel();
  assert.throws(() => build([{ type: 'draft', p: { angle: 5 } }]), /needs a body/);
});
