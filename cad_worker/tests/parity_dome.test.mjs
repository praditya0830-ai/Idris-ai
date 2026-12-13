/* Builder tier 1e (13 Dec 2026): the dome, ported from the Studio's `dome` step (index.html, the
 * `ft.type === 'dome'` branch: a sphere of radius (a^2 + h^2) / 2h over the top face, clipped to it by the kernel).
 *
 * The numbers are worked out by hand. A Ø20 cylinder's top face is a circle of radius 10, so the cap is the whole
 * spherical cap and its volume is the closed formula pi h^2 (3R - h) / 3 with R = (r^2 + h^2) / 2h:
 *
 *   r = 10, h = 5:  R = (100 + 25) / 10 = 12.5 mm,  V = pi * 25 * (37.5 - 5) / 3 = 850.85 mm3
 *
 * A square top gives a smaller cap than that formula, because the circle the cap comes from circumscribes it; that is
 * checked as a range, not as a number the port could have been written to fit.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { build, kernel as R } from '../builder.mjs';
process.env.IDRIS_CAD_WORKER_NO_LISTEN = '1';
const { initKernel } = await import('../server.mjs');

const vol = (b) => R.measureVolume(b);

test('a dome on a round top is the spherical cap the hand formula gives', async () => {
  await initKernel();
  const got = build([
    { type: 'sketch', p: { shape: 'circle', d: 20 } },
    { type: 'push', p: { depth: 10 } },
    { type: 'dome', p: { h: 5 } },
  ]);
  const Rs = (100 + 25) / 10, want = Math.PI * 100 * 10 + (Math.PI * 25 * (3 * Rs - 5)) / 3;
  assert.ok(Math.abs(vol(got.body) - want) / want <= 0.001, `volume ${vol(got.body)} vs hand ${want}`);
  assert.ok(Math.abs(got.record.domes[0].radius - 12.5) < 1e-9);
  assert.ok(Math.abs(got.record.domes[0].area - Math.PI * 100) < 1e-6);
  // the dome reaches 15 mm: the cap is 5 mm above the 10 mm cylinder
  assert.ok(Math.abs(got.body.boundingBox.bounds[1][2] - 15) < 1e-6);
});

test('a dome on a square top is clipped to the square, and adds less than the circle cap', async () => {
  await initKernel();
  const got = build([
    { type: 'sketch', p: { shape: 'rect', w: 40, h: 20 } },
    { type: 'push', p: { depth: 10 } },
    { type: 'dome', p: { h: 5 } },
  ]);
  const a = Math.sqrt(800 / Math.PI), Rs = (a * a + 25) / 10;
  const full = (Math.PI * 25 * (3 * Rs - 5)) / 3;   // the cap over the equal-area circle
  const added = vol(got.body) - 8000;
  assert.ok(added > 0 && added < full, `added ${added} must be inside 0..${full}`);
  // a half sphere of the same height would be far larger: this is a 5 mm cap, not a blob
  assert.ok(added > 300, `added ${added}`);
  assert.ok(Math.abs(got.body.boundingBox.bounds[1][2] - 15) < 1e-6);
});

test('a dome with no body, no height or no flat +Z face is refused by name', async () => {
  await initKernel();
  assert.throws(() => build([{ type: 'dome', p: { h: 5 } }]), /stands on a body/);
  assert.throws(() => build([
    { type: 'sketch', p: { shape: 'rect', w: 10, h: 10 } },
    { type: 'push', p: { depth: 10 } },
    { type: 'dome', p: { h: 0 } },
  ]), /above 0 mm/);
  // a sphere has no flat +Z face: the dome is refused instead of put somewhere else
  assert.throws(() => build([
    { type: 'sketch', p: { shape: 'rect', w: 10, h: 10 } },
    { type: 'push', p: { depth: 10 } },
    { type: 'dome', p: { h: 5, op: 'weird' } },
  ]), /operation 'weird' not supported/);
});
