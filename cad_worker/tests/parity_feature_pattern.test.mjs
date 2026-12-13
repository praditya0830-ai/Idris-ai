import test from 'node:test';
import assert from 'node:assert/strict';
import { build, kernel as R } from '../builder.mjs';
process.env.IDRIS_CAD_WORKER_NO_LISTEN = '1';
const { initKernel } = await import('../server.mjs');
test('linear feature pattern matches legacy repeated boss volume and bbox', async () => {
  await initKernel();
  const steps=[{type:'sketch',p:{shape:'rect',w:30,h:10}},{type:'push',p:{depth:2}},
    {type:'sketch',p:{shape:'rect',w:10,h:10,origin:2}},{type:'push',p:{depth:3}},
    {type:'pattern',p:{feature:'last',count:3,dx:10}}];
  const got=build(steps).body;
  const base=R.drawRectangle(30,10).sketchOnPlane('XY').extrude(2).translate([15,5,0]);
  const seed=R.drawRectangle(10,10).sketchOnPlane('XY',2).extrude(3).translate([5,5,0]);
  const legacy=base.fuse(seed).fuse(seed.clone().translate([10,0,0])).fuse(seed.clone().translate([20,0,0]));
  const v1=R.measureVolume(got),v2=R.measureVolume(legacy);
  assert.ok(Math.abs(v1-v2)/v2<=0.001,`volume ${v1} vs ${v2}`);
  const b1=got.boundingBox.bounds,b2=legacy.boundingBox.bounds;
  assert.deepEqual(b1.map(v=>v.map(x=>Math.round(x*1000)/1000)), b2.map(v=>v.map(x=>Math.round(x*1000)/1000))); 
});

test('translate moves the last feature, so a feature pattern follows it', async () => {
  // The bug this pins: `translate` moved only the body, so `pattern {feature:"last"}` copied the boss where it
  // was first built and the part came back with its instances at the old x. The box is wide enough that the
  // pattern still fits after the 5 mm shift (x = 10, 20, 30 inside a 0..30 body).
  await initKernel();
  const steps=[{type:'sketch',p:{shape:'rect',w:30,h:10}},{type:'push',p:{depth:2}},
    {type:'sketch',p:{shape:'rect',w:10,h:10,origin:2}},{type:'push',p:{depth:3}},
    {type:'translate',p:{by:[5,0,0]}},
    {type:'pattern',p:{feature:'last',count:3,dx:10}}];
  const got=build(steps).body;
  // The studio's recipe sketch starts at its plane origin, so a centred drawRectangle is moved to match: the body
  // ends at x = 0..30 + 5 and the boss at 5..15, so its copies sit at 15..25 and 25..35.
  const base=R.drawRectangle(30,10).sketchOnPlane('XY').extrude(2).translate([20,5,0]);
  const seed=R.drawRectangle(10,10).sketchOnPlane('XY',2).extrude(3).translate([10,5,0]);
  const legacy=base.fuse(seed).fuse(seed.clone().translate([10,0,0])).fuse(seed.clone().translate([20,0,0]));
  const v1=R.measureVolume(got),v2=R.measureVolume(legacy);
  assert.ok(Math.abs(v1-v2)/v2<=0.001,`volume ${v1} vs ${v2}`);
  const b1=got.boundingBox.bounds,b2=legacy.boundingBox.bounds;
  assert.deepEqual(b1.map(v=>v.map(x=>Math.round(x*1000)/1000)), b2.map(v=>v.map(x=>Math.round(x*1000)/1000)));
});

test('a mirror after a translate copies the moved feature', async () => {
  await initKernel();
  const steps=[{type:'sketch',p:{shape:'rect',w:40,h:20}},{type:'push',p:{depth:2}},
    {type:'sketch',p:{shape:'rect',w:6,h:6,origin:2}},{type:'push',p:{depth:3}},
    {type:'translate',p:{by:[8,0,0]}},
    {type:'mirror',p:{plane:'YZ'}}];
  const got=build(steps).body;
  // translate moves the whole body (base 0..40 -> 8..48, boss 0..6 -> 8..14); the mirror then copies the moved
  // boss across YZ, so the mirrored copy is the only geometry left of x = 0.
  const base=R.drawRectangle(40,20).sketchOnPlane('XY').extrude(2).translate([28,10,0]);
  const seed=R.drawRectangle(6,6).sketchOnPlane('XY',2).extrude(3).translate([11,3,0]);
  const legacy=base.fuse(seed).fuse(seed.clone().mirror('YZ',[0,0,0]));
  const v1=R.measureVolume(got),v2=R.measureVolume(legacy);
  assert.ok(Math.abs(v1-v2)/v2<=0.001,`volume ${v1} vs ${v2}`);
  const b1=got.boundingBox.bounds,b2=legacy.boundingBox.bounds;
  assert.deepEqual(b1.map(v=>v.map(x=>Math.round(x*1000)/1000)), b2.map(v=>v.map(x=>Math.round(x*1000)/1000)));
});
