// A synthetic single face, no camera access.
module.exports = async function(p, onFrame=()=>{}, scenario="front") {
  await p.route(/mediapipe|vision_bundle/,(r)=>r.fulfill({contentType:"application/javascript",body:`
    export const FilesetResolver={forVisionTasks:async()=>({})};
    const scenario=${JSON.stringify(scenario)};
    export const PoseLandmarker={createFromOptions:async()=>({close(){},detectForVideo(){
      const body=Array.from({length:17},(_,i)=>({x:i===11?.25:.75,y:.6,visibility:.95}));
      if(["hands","brief","raised"].includes(scenario)){
        body[15].y=body[16].y=(scenario==="raised"||(scenario==="brief"&&frames<4))?.25:.8;
        return {landmarks:[body]};
      }
      return {landmarks:scenario==="shoulders"?[body.slice(0,13)]:[]};
    }})};
    let frames=0;export const FaceLandmarker={createFromOptions:async()=>({close(){},detectForVideo(){
      const points=Array.from({length:468},()=>({x:.4,y:.4}));
      points[263].x=.58;
      const matrix=Array(16).fill(0);matrix[10]=1;
      if(scenario==="side")matrix[8]=.84;
      if(scenario==="inclined")matrix[9]=-.6;
      if(scenario==="shoulders")return {faceLandmarks:[]};
      if(++frames>8){const mode=${JSON.stringify(scenario)};if(mode==="away")return {faceLandmarks:[]};if(mode==="look_away")matrix[8]=1;if(mode==="posture_tilt")points[263].y=.51;}return {faceLandmarks:[points],facialTransformationMatrixes:[{data:matrix}]};
    }})};`}));
  await p.route("**/api/social/vision/frame",r=>{
    onFrame();
    return r.fulfill({contentType:"image/png",body:Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=","base64")});
  });
};
