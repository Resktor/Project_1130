import {useEffect, useRef, useState} from 'react';
import {WritingObserver} from '../../agent/writingObserver';
import {HandObservation, shoulders} from '../../agent/visionObserver';
import type {Welcome} from './session';

export type Trigger = 'idle' | 'retry' | 'map' | 'edits' | 'hands';
export type ObservationMode = 'off' | 'activity' | 'camera';

async function observeHands(signal: AbortSignal) {
  const {FilesetResolver, PoseLandmarker} = await import('@mediapipe/tasks-vision');
  const files = await FilesetResolver.forVisionTasks('/vision');
  signal.throwIfAborted();
  const detector = await PoseLandmarker.createFromOptions(files, {
    baseOptions: {modelAssetPath:'/vision/pose_landmarker_lite.task', delegate:'CPU'},
    runningMode:'VIDEO', numPoses:2,
  });
  const hands = new HandObservation();
  let present = 0;
  try {
    for (let i=0; i<16; i++) {
      signal.throwIfAborted();
      const r = await fetch('/api/social/vision/frame', {
        method:'POST', headers:{'X-Classroom':'social'}, cache:'no-store', signal,
      });
      if (!r.ok) throw new Error('camera');
      const frame = await createImageBitmap(await r.blob());
      try {
        signal.throwIfAborted();
        const now = performance.now();
        const people = detector.detectForVideo(frame, now).landmarks;
        if (people.length > 1) return 'unclear';
        present = shoulders(people) ? present+1 : 0;
        if (hands.update(people, now).sustained) return 'hands';
      } finally { frame.close(); }
      await new Promise(resolve=>window.setTimeout(resolve,350));
    }
    return present >= 3 ? 'present' : 'unclear';
  } finally { detector.close(); }
}

// Unsent input stays in this tab. Only a trigger name is passed to the lesson.
export function useObservation(w: Welcome, teaching: boolean) {
  const session=w.s, lesson=session?.workshop;
  const sid=session?.sessionId, task=lesson?.bonus || lesson?.key;
  const [cameraEnabled, setCameraEnabled] = useState(false);
  const mode: ObservationMode = lesson?.quiet ? 'off' : cameraEnabled ? 'camera' : 'activity';
  const [notice, notify] = useState('');
  const lastOffer = useRef(0);
  const send = useRef(w.send);
  send.current = w.send;
  useEffect(()=>{
    lastOffer.current=0;
    setCameraEnabled(false);
  },[sid]);
  function changeMode(value:ObservationMode) {
    setCameraEnabled(value==='camera');
    if ((value==='off') !== !!lesson?.quiet) {
      void send.current({type: value==='off' ? 'quiet_on' : 'quiet_off'});
    }
  }

  const eligible = !!lesson?.agent && mode!=='off' && !teaching && !w.busy && !w.playing &&
    !w.error && !w.audioError && !session?.speaking && !lesson.offer && !lesson.focus?.card && !lesson.assistance &&
    lesson.offeredFor!==task && session?.floorOwner==='student' && session.currentDirective.status==='completed';
  const wrongMap=lesson?.mapNote?.match===false;
  const retry=(lesson?.attempts || 0)>=2;
  useEffect(()=>{
    notify('');
    if (!eligible) return;
    let timer=0, countdown=0, deadline=0, composing=false;
    let controller: AbortController | undefined;
    const edits=new WritingObserver();
    const field=document.querySelector<HTMLInputElement>('.volunteer-answer input');
    edits.reset(field?.value || '');
    function stop() {
      clearTimeout(timer); clearTimeout(countdown); clearTimeout(deadline);
      controller?.abort(); controller=undefined;
      notify('');
    }
    function active() {
      return !document.hidden && document.hasFocus() && !composing;
    }
    async function offer(trigger: Trigger) {
      if (!active()) return;
      if (mode==='camera') {
        const camera=new AbortController();
        controller=camera;
        deadline=window.setTimeout(()=>{
          camera.abort();
          notify('取景超时，本题暂停观察');
        },8000);
        notify('悟空正在观察举手 · 继续输入可停止');
        try {
          const result=await observeHands(camera.signal);
          if (camera.signal.aborted || !active()) return;
          if (result==='unclear') return notify('未看清单人画面，本题不打扰');
          if (result==='hands') trigger='hands';
        } catch {
          if (!camera.signal.aborted) notify('无法取景，可改用操作提醒');
          return;
        } finally {
          if (controller===camera) clearTimeout(deadline);
        }
      }
      if (!active()) return;
      lastOffer.current=Date.now();
      notify('');
      void send.current({type:'offer_help',trigger});
    }
    function arm() {
      stop();
      if (!active()) return;
      const revised=edits.repeated(performance.now()) || edits.hasDuplicate();
      const trigger=wrongMap?'map':revised?'edits':retry?'retry':'idle';
      const delay=Math.max(trigger==='idle'?12000:trigger==='retry'?10000:8000,
        lastOffer.current+60000-Date.now());
      countdown=window.setTimeout(()=>notify(mode==='camera'?'3 秒后观察举手 · 输入可取消':'3 秒后悟空会询问 · 输入可取消'),delay-3000);
      timer=window.setTimeout(()=>void offer(trigger),delay);
    }
    function onEvent(event:Event) {
      if (event.type==='compositionstart') composing=true;
      if (event.type==='compositionend') composing=false;
      if (event.type==='input' && event.target===field && !composing) edits.edit(field?.value || '',performance.now());
      if (event.type==='blur') stop();
      else arm();
    }
    const events=['input','keydown','pointerdown','compositionstart','compositionend','visibilitychange'];
    // Let React commit the controlled field value before clearing a visible countdown.
    for (const e of events) document.addEventListener(e,onEvent);
    window.addEventListener('blur',onEvent);
    window.addEventListener('focus',onEvent);
    arm();
    return ()=>{
      stop();
      for(const e of events) document.removeEventListener(e,onEvent);
      window.removeEventListener('blur',onEvent);
      window.removeEventListener('focus',onEvent);
    };
  },[eligible,mode,sid,task,session?.sessionVersion,wrongMap,retry]);
  return {mode, changeMode, notice};
}
