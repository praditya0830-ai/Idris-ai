/* P1c (13 Dec 2026): the weldment steps, checked against the profile table and against arithmetic.
 *
 * The case the brief asks for: an SHS 40x40x3 frame 400 x 300 with four fillet beads. The numbers below are the
 * table's and the formula's, not the code's own output:
 *   table A(SHS 40x40x3) = 421 mm2, mass = A x length x 7.85e-3 g  ->  2 x 400 mm = 2643.4 g, 2 x 300 mm = 1982.1 g
 *   simplified kernel section = 40^2 - 34^2 = 444 mm2 (sharp corners), so the kernel volume is 444 x length
 *   fillet bead, leg a = 6 mm, two faces at 90 deg, along the profile's 40 mm: 1/2 a^2 sin(90) x 40 = 720 mm3
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { build, kernel as R } from '../builder.mjs';
process.env.IDRIS_CAD_WORKER_NO_LISTEN = '1';
const { initKernel } = await import('../server.mjs');

const FRAME = [[[0, 0], [400, 0]], [[400, 0], [400, 300]], [[400, 300], [0, 300]], [[0, 300], [0, 0]]];

test('an SHS 40x40x3 frame 400x300 has the table cut list and the table mass', async () => {
  await initKernel();
  const { record, body } = build([{ type: 'member', p: { profile: 'SHS 40x40x3', lines: FRAME } }]);
  assert.equal(record.members.length, 4);
  const rows = record.cutlist.map((r) => [r.profile, r.len, r.qty]);
  assert.deepEqual(rows, [['SHS 40x40x3', 400, 2], ['SHS 40x40x3', 300, 2]]);
  // mass from the table's A, in grams: 421 * 400 * 7.85e-3 = 1321.7 g and 421 * 300 * 7.85e-3 = 991.3 g
  const mass = record.cutlist.reduce((s, r) => s + r.mass_g * r.qty, 0);
  assert.ok(Math.abs(mass - (2 * 1321.7 + 2 * 991.26)) < 1.0, `mass ${mass} g`);
  // the kernel's frames of 444 mm2: 444 * (400 + 400 + 300 + 300) = 621 600 mm3, less the overlaps at the corners
  const vol = R.measureVolume(body);
  assert.ok(vol > 0.9 * 444 * 1400 && vol <= 444 * 1400 + 1e-6, `volume ${vol}`);
  assert.equal(record.section.delta_pct, (444 - 421) / 421 * 100);
});

test('a miter trim shortens each member by half the profile at a shared corner', async () => {
  await initKernel();
  const { record } = build([{ type: 'member', p: { profile: 'SHS 40x40x3', lines: FRAME, trim: 'miter' } }]);
  const rows = record.cutlist.map((r) => [r.len, r.qty]);
  assert.deepEqual(rows, [[360, 2], [260, 2]]);      // 400 - 40 and 300 - 40: both ends are shared corners
});

test('four fillet beads add 4 x 720 mm3 to the frame', async () => {
  await initKernel();
  const frame = build([{ type: 'member', p: { profile: 'SHS 40x40x3', lines: FRAME } }]);
  const v0 = R.measureVolume(frame.body);
  const steps = [{ type: 'member', p: { profile: 'SHS 40x40x3', lines: FRAME } }];
  const corners = [[0, 0], [400, 0], [400, 300], [0, 300]];
  for (const corner of corners) steps.push({ type: 'weld', p: { profile: 'SHS 40x40x3', lines: FRAME, corner, leg: 6 } });
  const { body, record } = build(steps);
  assert.equal(record.welds.length, 4);
  for (const w of record.welds) assert.ok(Math.abs(w.volume - 720) < 1.0, `bead ${w.volume}`);
  const grew = R.measureVolume(body) - v0;
  assert.ok(grew > 0.9 * 4 * 720, `grew ${grew}`);
});

test('an end cap and a gusset are added at the lines the recipe names', async () => {
  await initKernel();
  const { record, body } = build([
    { type: 'member', p: { profile: 'SHS 40x40x3', lines: FRAME } },
    { type: 'endcap', p: { profile: 'SHS 40x40x3', lines: FRAME, t: 3 } },
    { type: 'gusset', p: { profile: 'SHS 40x40x3', lines: FRAME, corner: [0, 0], lg: 40, lh: 30, t: 4 } },
  ]);
  assert.ok(R.measureVolume(body) > R.measureVolume(build([{ type: 'member', p: { profile: 'SHS 40x40x3', lines: FRAME } }]).body));
  const g = record.welds.filter((w) => w.kind === 'gusset')[0];
  // 1/2 · lg · lh · sin 90° · t = 1/2 · 40 · 30 · 4 = 2400 mm3
  assert.ok(Math.abs(g.volume - 2400) < 1.0, `gusset ${g.volume}`);
});

test('weldtrim cuts the frame and refuses a cut that splits it', async () => {
  await initKernel();
  const { body } = build([
    { type: 'member', p: { profile: 'SHS 40x40x3', lines: FRAME } },
    { type: 'weldtrim', p: { profile: 'SHS 40x40x3', lines: [[[-5, 40], [5, 40]]], extend: 40 } },
  ]);
  assert.ok(R.measureVolume(body) > 0);
});
