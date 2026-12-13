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
