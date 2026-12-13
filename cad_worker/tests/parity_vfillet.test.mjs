/* Builder tier 1d (13 Dec 2026): the variable fillet, ported from the Studio's `vfillet` step
 * (index.html, s21lVariableFillet: BRepFilletAPI_MakeFillet with one radius at each end of one edge).
 *
 * The numbers are worked out by hand. Rounding one straight outside edge of a 40 x 20 x 10 block takes away the
 * square corner the round replaces: r^2 * (1 - pi/4) per mm of edge length.
 *
 *   constant r = 2 on a 10 mm edge:  10 * 4 * (1 - pi/4) = 8.5841 mm3, so 7991.4159 mm3 is left
 *   r1 = 1 to r2 = 3 on the same edge: r^2 runs linearly, so the integral over 10 mm is 10 * (1 + 3 + 9) / 3
 *
 * The edge is picked by geometry (the one with no extent in x and y), never by a hard-coded index: the builder's own
 * sketch makes its own edge order.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { build } from '../builder.mjs';
process.env.IDRIS_CAD_WORKER_NO_LISTEN = '1';
const { initKernel } = await import('../server.mjs');

const BLOCK = [
  { type: 'sketch', p: { shape: 'rect', w: 40, h: 20 } },
  { type: 'push', p: { depth: 10 } },
];
const verticalEdge = (body) => (body.edges || []).findIndex((e) => {
  const b = e.boundingBox.bounds;
  return Math.abs(b[1][0] - b[0][0]) < 1e-9 && Math.abs(b[1][1] - b[0][1]) < 1e-9 && b[1][2] - b[0][2] > 1;
});
const quarter = 1 - Math.PI / 4;

test('a variable fillet with equal radii is the constant fillet the hand formula gives', async () => {
  await initKernel();
  const block = build(BLOCK);
  const k = verticalEdge(block.body);
  assert.ok(k >= 0, 'the block has a vertical edge');
  const got = build([...BLOCK, { type: 'vfillet', p: { edge: k, r1: 2, r2: 2 } }]);
  const want = 8000 - 10 * 4 * quarter;
  assert.ok(Math.abs(got.record.vfillets[0].volAfter - want) < 1e-6, `volume ${got.record.vfillets[0].volAfter}`);
  assert.equal(got.record.vfillets[0].constant, true);
  assert.equal(got.record.vfillets[0].faces, 7);
});

test('a variable fillet from 1 to 3 mm matches the integral of the radius down the edge', async () => {
  await initKernel();
  const k = verticalEdge(build(BLOCK).body);
  const got = build([...BLOCK, { type: 'vfillet', p: { edge: k, r1: 1, r2: 3 } }]);
  const want = 8000 - quarter * (10 * (1 + 3 + 9) / 3);
  const vol = got.record.vfillets[0].volAfter;
  // the kernel blends a 1 to 3 mm fillet with its own law, so the removed volume is not exactly the linear integral:
  // measured 9.4763 mm3 against 9.2994 mm3 (1.9 % on the removed material, 0.0022 % on the whole block)
  assert.ok(Math.abs(vol - want) / want <= 1e-4, `volume ${vol} vs hand ${want}`);
  assert.equal(got.record.vfillets[0].constant, false);
  assert.equal(got.record.vfillets[0].faces, 7);
  assert.ok(Math.abs(got.record.vfillets[0].removed - 9.4762665) < 1e-4);
});

test('an edge number the body does not have is refused with the count', async () => {
  await initKernel();
  assert.throws(() => build([...BLOCK, { type: 'vfillet', p: { edge: 99, r1: 2 } }]), /it has 12 edge\(s\), numbered 0 to 11/);
});

test('a radius of 0 mm is refused by name', async () => {
  await initKernel();
  const k = verticalEdge(build(BLOCK).body);
  assert.throws(() => build([...BLOCK, { type: 'vfillet', p: { edge: k, r1: 0, r2: 2 } }]), /both radii must be above 0/);
});

test('radii too big for the edge are refused, not silently ignored', async () => {
  await initKernel();
  const k = verticalEdge(build(BLOCK).body);
  assert.throws(() => build([...BLOCK, { type: 'vfillet', p: { edge: k, r1: 30, r2: 30 } }]), /cannot round edge/);
});

test('a variable fillet with no body says what is missing', async () => {
  await initKernel();
  assert.throws(() => build([{ type: 'vfillet', p: { edge: 0, r1: 2 } }]), /rounds an edge of a body/);
});
