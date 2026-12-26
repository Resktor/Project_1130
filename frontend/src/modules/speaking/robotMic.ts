import type {Session} from './session';

// Feed only a remote track to the recognizer. Never route the learner back to speakers.
export async function openRobotMic(s:Session, signal:AbortSignal, lost:()=>void) {
  return openTurn('/api/speaking/sessions/'+encodeURIComponent(s.sessionId)+'/microphone',
    {studentId:s.studentId,version:s.sessionVersion},signal,lost);
}

export function openLessonMic(id:string, body:object, signal:AbortSignal, lost:()=>void) {
  return openTurn('/api/classroom/lessons/'+encodeURIComponent(id)+'/microphone',body,signal,lost);
}

async function openTurn(path:string, body:object, signal:AbortSignal, lost:()=>void) {
  signal.throwIfAborted();
  if (Number(navigator.userAgent.match(/Chrome\/(\d+)/)?.[1] || 0)<140)
    throw new Error('请用新版 Chrome 接收悟空麦克风。');
  const ctx=new AudioContext();
  const destination=ctx.createMediaStreamDestination();
  const close=()=>{
    destination.stream.getTracks().forEach(t=>t.stop());
    void ctx.close().catch(()=>{});
  };
  signal.addEventListener('abort',close,{once:true});
  await ctx.resume();
  signal.throwIfAborted();
  const response=await fetch(path,{
    method:'POST',cache:'no-store',credentials:'same-origin',signal,
    headers:{'Content-Type':'application/json','X-Classroom':'speaking'},
    body:JSON.stringify(body),
  });
  if (!response.ok || !response.body || response.headers.get('X-Audio-Format')!=='pcm16le-16000-mono')
    throw new Error('悟空麦克风未连接，请检查机身桥接和录音权限。');
  const reader=response.body.getReader();
  let at=0,carry=-1;
  async function pump() {
    while (!signal.aborted) {
      const {done,value}=await reader.read();
      if (done || !value) break;
      const offset=carry<0 ? 0 : 1;
      const n=(value.length+offset)>>1;
      if (n) {
        const audio=ctx.createBuffer(1,n,16000);
        const floats=audio.getChannelData(0);
        for(let i=0;i<n;i++){
          const j=i*2-offset;
          const sample=(j<0?carry:value[j]) | value[j+1]<<8;
          floats[i]=(sample<<16>>16)/32768;
        }
        const node=ctx.createBufferSource();
        node.buffer=audio;
        node.connect(destination);
        // Don't accumulate a backlog when several network packets arrive at once.
        at=Math.max(at,ctx.currentTime+.035);
        if(at>ctx.currentTime+1.5) throw new Error('Audio delayed');
        node.start(at);
        at+=audio.duration;
      }
      carry=(value.length+offset)%2?value[value.length-1]:-1;
    }
  }
  void pump().catch(()=>{}).finally(()=>{if(!signal.aborted) lost()});
  return destination.stream;
}
