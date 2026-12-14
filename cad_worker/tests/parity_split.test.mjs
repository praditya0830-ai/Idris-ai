/* Builder tier 1f (13 Dec 2026): split, ported from the Studio's `split` step (index.html, the `ft.type === 'split'`
 * branch: a big box each side of the plane, `body.intersect` and `body.cut`).
 *
 * The numbers are worked out by hand: a 40 x 20 x 10 block cut at x = 15 gives 25 x 20 x 10 = 5000 mm3 on the side
 * the +X normal points to (x >= 15) and 15 x 20 x 10 = 3000 mm3 on the other side.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { build, kernel as R } from '../builder.mjs';
process.env.IDRIS_CAD_WORKER_NO_LISTEN = '1';
const { initKernel } = await import('../server.mjs');

const BLOCK = [
  { type: 'sketch', p: { shape: 'rect', w: 40, h: 20 } },
  { type: 'push', p: { depth: 10 } },
];

test('a split at x = 15 keeps the 5000 mm3 side and measures the other at 3000', async () => {
  await initKernel();
  const got = build([...BLOCK, { type: 'split', p: { plane: 'YZ', at: 15 } }]);
  assert.ok(Math.abs(R.measureVolume(got.body) - 5000) < 1e-6, `volume ${R.measureVolume(got.body)}`);
  const s = got.record.splits[0];
  assert.ok(Math.abs(s.positive - 5000) < 1e-6 && Math.abs(s.negative - 3000) < 1e-6);
  assert.equal(s.keep, 'positive');
});

test('keeping the negative side returns the 3000 mm3 half', async () => {
  await initKernel();
  const got = build([...BLOCK, { type: 'split', p: { plane: 'YZ', at: 15, keep: 'negative' } }]);
  assert.ok(Math.abs(R.measureVolume(got.body) - 3000) < 1e-6, `volume ${R.measureVolume(got.body)}`);
});

test('a plane that misses the part is refused, not returned whole', async () => {
  await initKernel();
  assert.throws(() => build([...BLOCK, { type: 'split', p: { plane: 'YZ', at: 90 } }]), /does not cut the part/);
});

test('a split with no plane position, no body or an unknown plane is refused by name', async () => {
  await initKernel();
  assert.throws(() => build([...BLOCK, { type: 'split', p: {} }]), /needs its position at/);
  assert.throws(() => build([{ type: 'split', p: { at: 5 } }]), /split needs a body/);
  assert.throws(() => build([...BLOCK, { type: 'split', p: { plane: 'AB', at: 5 } }]), /is not XY, XZ or YZ/);
});
