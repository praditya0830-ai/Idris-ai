import test from 'node:test';
import assert from 'node:assert/strict';
import { build, kernel as R } from '../builder.mjs';
process.env.IDRIS_CAD_WORKER_NO_LISTEN = '1';
const { initKernel } = await import('../server.mjs');

test('mirror matches Studio legacy Repeat(kind=mirror) on the last added feature (volume and bounds)', async () => {
  await initKernel();
  const recipe = [
    { id: 's1', type: 'sketch', p: { shape: 'rect', w: 12, h: 8, at: [1, 0] } },
    { id: 's2', type: 'push', p: { depth: 5 } },
    { id: 's3', type: 'mirror', p: { plane: 'YZ' } },
  ];
  const out = build(recipe);
  const b = out.body.boundingBox.bounds;
  // Golden values measured on Studio's legacy buildPart feature tree: Shape box 12×8×5 centered at (7,4),
  // mapped to the builder's lower-left sketch origin (1,0), then Repeat(kind=mirror, plane=YZ).
  assert.ok(Math.abs(R.measureVolume(out.body) - 960) < 0.96);
  assert.deepEqual(b.map((v) => v.map((x) => Math.round(x * 1000) / 1000)), [[-13, 0, 0], [13, 8, 5]]);
  assert.match(out.record.built[2].summary, /mirror.*YZ/);
});

test('mirror has a strict plane selector', async () => {
  await initKernel();
  assert.throws(() => build([
    { type: 'sketch', p: { shape: 'rect', w: 5, h: 5 } },
    { type: 'push', p: { depth: 5 } },
    { type: 'mirror', p: { plane: 'arbitrary' } },
  ]), /mirror plane.*not YZ, XZ or XY/);
});
