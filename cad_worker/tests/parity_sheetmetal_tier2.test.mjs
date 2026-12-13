/* Sheet metal tier 2 (13 Dec 2026): the forming tool (emboss / lance), ported from the Studio's `form` step.
 *
 * The numbers are the spherical cap's own: the punch radius follows from the diameter and the depth,
 * Rs = (d^2/4 + depth^2) / (2 depth), and the cap above the sheet is V = pi h^2 (3Rs - h) / 3.
 *   d = 20, depth = 2  ->  Rs = 26 mm, V = pi * 4 * 76 / 3 = 318,35 mm3
 *   a lance is that cap with one half cut away: V / 2 = 159,17 mm3
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { build, kernel as R } from '../builder.mjs';
process.env.IDRIS_CAD_WORKER_NO_LISTEN = '1';
const { initKernel } = await import('../server.mjs');

const PLATE = [
  { type: 'sketch', p: { shape: 'rect', w: 60, h: 40 } },
  { type: 'push', p: { depth: 3 } },
];

test('an emboss is a spherical cap of the punch, with the radius the diameter and depth give', async () => {
  await initKernel();
  const got = build([...PLATE, { type: 'form', p: { kind: 'emboss', d: 20, depth: 2, at: [30, 20] } }]);
  const plate = 60 * 40 * 3, cap = Math.PI * 4 * (3 * 26 - 2) / 3;
  assert.ok(Math.abs(R.measureVolume(got.body) - (plate + cap)) / (plate + cap) < 0.005,
    `volume ${R.measureVolume(got.body)}, want ${plate + cap}`);
  assert.ok(Math.abs(got.record.forms[0].radius - 26) < 1e-9);
});

test('a lance is half of that cap', async () => {
  await initKernel();
  const got = build([...PLATE, { type: 'form', p: { kind: 'lance', d: 20, depth: 2, at: [30, 20] } }]);
  const plate = 60 * 40 * 3, half = Math.PI * 4 * (3 * 26 - 2) / 6;
  assert.ok(Math.abs(R.measureVolume(got.body) - (plate + half)) / (plate + half) < 0.01,
    `volume ${R.measureVolume(got.body)}, want ${plate + half}`);
});

test('a form deeper than its radius, or off the sheet, is refused with a reason', async () => {
  await initKernel();
  assert.throws(() => build([...PLATE, { type: 'form', p: { d: 20, depth: 12, at: [30, 20] } }]),
    /deeper than its radius/);
  assert.throws(() => build([...PLATE, { type: 'form', p: { d: 20, depth: 2, at: [2, 2] } }]),
    /not fully on the sheet/);
  assert.throws(() => build([...PLATE, { type: 'form', p: { kind: 'bulge', d: 20, depth: 2, at: [30, 20] } }]),
    /not one this worker builds/);
});

test('a form with no sheet before it says what is missing', async () => {
  await initKernel();
  assert.throws(() => build([{ type: 'form', p: { d: 20, depth: 2 } }]), /needs a sheet/);
});
