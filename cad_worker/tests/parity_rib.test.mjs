/* Builder tier 1c (13 Dec 2026): the rib, ported from the Studio's `rib` step (index.html, the
 * `ft.type === 'rib'` branch: one straight line, thickness across it, height up from its plane).
 *
 * The numbers are worked out by hand: a 60 x 60 x 5 plate is 18000 mm3, and a 40 mm line with a 4 mm wall 5 mm high
 * is 40 x 4 x 5 = 800 mm3, so the plate with the rib on it is 18800 mm3. A vertical line of the same length gives the
 * same wall, turned 90 deg.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { build, kernel as R } from '../builder.mjs';
process.env.IDRIS_CAD_WORKER_NO_LISTEN = '1';
const { initKernel } = await import('../server.mjs');

const vol = (b) => R.measureVolume(b);
const plate = [
  { type: 'sketch', p: { shape: 'rect', w: 60, h: 60 } },
  { type: 'push', p: { depth: 5 } },
];

test('a rib stands a 40 x 4 x 5 wall on the plate, on the line it was drawn on', async () => {
  await initKernel();
  const got = build([
    ...plate,
    { type: 'sketch', p: { points: [[10, 10], [50, 10]], closed: false, origin: 5 } },
    { type: 'rib', p: { t: 4, h: 5 } },
  ]);
  assert.ok(Math.abs(vol(got.body) - (18000 + 800)) < 1e-6, `volume ${vol(got.body)}`);
  // the plate plus the rib reaches z = 10, and the rib itself is the box the line describes
  assert.ok(Math.abs(got.body.boundingBox.bounds[1][2] - 10) < 1e-6);
  const rib = build([
    { type: 'sketch', p: { points: [[10, 10], [50, 10]], closed: false, origin: 5 } },
    { type: 'rib', p: { t: 4, h: 5 } },
  ]).body.boundingBox.bounds;
  assert.ok(Math.abs(rib[0][0] - 10) < 1e-6 && Math.abs(rib[1][0] - 50) < 1e-6, `x ${rib[0][0]}..${rib[1][0]}`);
  assert.ok(Math.abs(rib[0][1] - 8) < 1e-6 && Math.abs(rib[1][1] - 12) < 1e-6, `y ${rib[0][1]}..${rib[1][1]}`);
  assert.ok(Math.abs(rib[0][2] - 5) < 1e-6 && Math.abs(rib[1][2] - 10) < 1e-6, `z ${rib[0][2]}..${rib[1][2]}`);
  assert.equal(got.record.ribs.length, 1);
  assert.equal(got.record.ribs[0].len, 40);
});

test('a vertical line gives the same wall, turned 90 deg', async () => {
  await initKernel();
  const got = build([
    ...plate,
    { type: 'sketch', p: { points: [[10, 10], [10, 50]], closed: false, origin: 5 } },
    { type: 'rib', p: { t: 4, h: 5 } },
  ]);
  assert.ok(Math.abs(vol(got.body) - (18000 + 800)) < 1e-6, `volume ${vol(got.body)}`);
  const rib = build([
    { type: 'sketch', p: { points: [[10, 10], [10, 50]], closed: false, origin: 5 } },
    { type: 'rib', p: { t: 4, h: 5 } },
  ]).body.boundingBox.bounds;
  assert.ok(Math.abs(rib[0][0] - 8) < 1e-6 && Math.abs(rib[1][0] - 12) < 1e-6, `x ${rib[0][0]}..${rib[1][0]}`);
  assert.ok(Math.abs(rib[0][1] - 10) < 1e-6 && Math.abs(rib[1][1] - 50) < 1e-6, `y ${rib[0][1]}..${rib[1][1]}`);
});

test('a rib on a named sketch builds on that sketch\'s own plane', async () => {
  await initKernel();
  const got = build([
    ...plate,
    { type: 'sketch', id: 'line', p: { plane: 'XZ', points: [[10, 0], [50, 0]], closed: false, origin: [0, -5, 0] } },
    { type: 'rib', p: { sketch: 'line', t: 4, h: 5 } },
  ]);
  assert.ok(Math.abs(vol(got.body) - (18000 + 800)) < 1e-6, `volume ${vol(got.body)}`);
  assert.equal(got.record.ribs[0].plane, 'XZ');
});

test('a sketch with more than one line is refused by name', async () => {
  await initKernel();
  assert.throws(() => build([
    ...plate,
    { type: 'sketch', p: { points: [[10, 10], [50, 10], [50, 50]], closed: false, origin: 5 } },
    { type: 'rib', p: { t: 4, h: 5 } },
  ]), /exactly one straight line; this sketch has 3 point/);
});

test('a rib with no thickness or height says what is missing', async () => {
  await initKernel();
  const line = { type: 'sketch', p: { points: [[10, 10], [50, 10]], closed: false, origin: 5 } };
  assert.throws(() => build([line, { type: 'rib', p: { h: 5 } }]), /needs its thickness t/);
  assert.throws(() => build([line, { type: 'rib', p: { t: 4 } }]), /needs its height h/);
});
