import assert from 'node:assert/strict';
import {VisionObserver, limit, pose} from '../frontend/src/agent/visionObserver.ts';
const front={yaw:0,tilt:0};
const cases={look_away:{yaw:40},posture_tilt:{tilt:23}};
const points=Array.from({length:468},()=>({x:.4,y:.4}));
points[263]={x:.58,y:.4};
const matrix=Array(16).fill(0);matrix[10]=1;
const staticPose = pose(matrix,points);
assert.ok(staticPose && !("scale" in staticPose));
const sizeChange = new VisionObserver();
for(let t=0;t<12000;t+=400){
  if(t===4000)points[263].x=.74;
  assert.equal(sizeChange.update(pose(matrix,points),t),null);
}
points[263].x=.58;
for(const [name,delta] of Object.entries(cases)){
 const observer=new VisionObserver();
 for(let t=0;t<=3000;t+=500)observer.update(front,t);
 assert.ok(observer.base);
 assert.equal(observer.update(front,3500),null);
 const changed={...front,...delta};
 const event=observer.update(changed,4000);
 assert.equal(event.signal,name);
 const id=observer.epoch;
 for(let t=500;t<=1000*limit[name];t+=500){
   const sample=observer.update(changed,4000+t);
   assert.equal(sample.seconds>=limit[name],t===1000*limit[name]);
   assert.equal(observer.epoch,id);
 }
 const now=4000+1000*limit[name];
 assert.equal(observer.update(front,now+500),null);
 assert.notEqual(observer.epoch,id);
 observer.update(changed,now+1000);
 assert.equal(observer.update(null,now+1500),null);
 assert.equal(observer.update(changed,now+2000).seconds,0);
 assert.equal(observer.update(changed,now+5000).seconds,0);
}
console.log('PASS calibration, duration gates, return, missed frames, stale result cancellation');
for (const initial of [{...front,yaw:62},{...front,tilt:-23}]) {
 const observer = new VisionObserver();
 for (let t=0;t<10000;t+=500) assert.equal(observer.update(initial,t),null);
 assert.equal(observer.base,undefined);
 for (let t=10000;t<14500;t+=500) assert.equal(observer.update(front,t),null);
 assert.ok(observer.base);
}
console.log('PASS no false reminder on return from sideways initial pose');
const noisy=new VisionObserver();
for(const [i,yaw] of [0,18,1,-15,0,1,0].entries())noisy.update({...front,yaw},i*440);
assert.equal(noisy.base.yaw,0);
console.log('PASS two outliers during calibration');

const side=new VisionObserver();
for(let i=0;i<7;i++) side.update({...front,yaw:40},i*350);
assert.equal(side.base.yaw,40);
assert.equal(side.update(front,2800),null);
const repeat = new VisionObserver(side.base);
for(let i=0;i<3;i++) repeat.update({...front,yaw:42},i*350);
assert.ok(repeat.reused);
assert.equal(repeat.update({...front,pitch:28,yaw:-25},1400),null);
assert.ok(repeat.reading);
const moved=new VisionObserver(side.base);
for(let i=0;i<7;i++) moved.update(front,i*350);
assert.equal(moved.reused,false);
assert.equal(moved.base.yaw,0);
moved.update({...front,yaw:40},2600);
assert.equal(moved.update({...front,yaw:-40},3200).seconds,0);
const {shoulders}=await import('../frontend/src/agent/visionObserver.ts');
const body=Array.from({length:13},(_,i)=>({x:i===11?.25:.71,y:.7,visibility:.88}));
assert.ok(shoulders([body]));
assert.ok(!shoulders([body,body]));
body[11].visibility=.1;
assert.ok(!shoulders([body]));
console.log('PASS natural side view, reference recheck, down, position change, opposite motion, shoulders');
const {HandObservation}=await import('../frontend/src/agent/visionObserver.ts');
const raised=Array.from({length:17},(_,i)=>({x:i%2?.3:.7,y:i>=15?.2:.62,visibility:.9}));
const hands=new HandObservation();
for(let t=0;t<3000;t+=500) assert.ok(!hands.update([raised],t).sustained);
assert.ok(hands.update([raised],3000).sustained);
assert.ok(!hands.update([raised,raised],3500).visible);
assert.ok(!hands.update([raised],4000).sustained);
raised[16].y=.8;
assert.ok(!hands.update([raised],4500).raised);
raised[16].visibility=.3;
assert.ok(!hands.update([raised],5000).visible);
console.log('PASS hand duration, multiple people, single raised wrist, partial occlusion');
