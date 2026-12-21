import {useEffect, useLayoutEffect, useRef, useState, type Dispatch, type SetStateAction} from 'react';
import {openRobotMic} from './robotMic';
import {say, type Welcome} from './session';

type Recognizer = {
  lang:string; continuous:boolean; interimResults:boolean;
  start(track:MediaStreamTrack):void;
  abort():void;
  onstart:()=>void;
  onspeechstart:()=>void;
  onresult:(e:{results:SpeechRecognitionResultList})=>void;
  onerror:(e:{error:string})=>void;
  onend:()=>void;
};
type Constructor = new()=>Recognizer;
const browser = window as Window & {SpeechRecognition?:Constructor; webkitSpeechRecognition?:Constructor};
const Recognition = browser.SpeechRecognition || browser.webkitSpeechRecognition;
export const voiceAvailable = !!Recognition && !!navigator.mediaDevices?.getUserMedia;
export const voiceNotice = '仅在学生话轮收音。浏览器可能将语音发送到在线识别服务。课堂不保存录音，DeepSeek 只接收文字。';

export function useVoiceMode(w:Welcome) {
  const [source, setSource] = useState<'robot'|'local'>('robot');
  const [enabled, enable] = useState(false);
  const [talking, speak] = useState(false);
  const [error, report] = useState('');
  const active = w.audioMode==='robot' && w.s?.phase!=='done';
  useEffect(()=>{
    if (!active) enable(false);
    if (!enabled) return;
    const leave = ()=>enable(false);
    const hide = ()=>{ if (document.hidden) leave(); };
    window.addEventListener('pagehide', leave);
    window.addEventListener('blur', leave);
    document.addEventListener('visibilitychange',hide);
    return ()=>{
      window.removeEventListener('pagehide', leave);
      window.removeEventListener('blur', leave);
      document.removeEventListener('visibilitychange',hide);
    };
  },[enabled,active]);
  return {source, changeSource(value:string) {
      enable(false);
      report('');
      setSource(value==='local'?'local':'robot');
    },enabled:enabled && active, talking, speak, error, report, enable,
    toggle(on:boolean){report(''); enable(on && voiceAvailable)}};
}

// Yes/no applies only to an outstanding help offer. Other English belongs to the student.
export function answerEvent(text:string, offer:boolean) {
  const phrase=text.toLowerCase().replace(/[.,!?]/g,'').trim().replace(/\s+/g,' ');
  if (offer) {
    if (/^(yes|yeah|sure|ok|okay)( please| thanks| thank you)?$/.test(phrase) ||
        /^(a hint please|please help me|please do)$/.test(phrase)) return {type:'accept_help'} as const;
    if (/^(no|nope)( thanks| thank you| please)?$/.test(phrase) ||
        /^(not yet|let me think|give me a moment)$/.test(phrase)) return {type:'dismiss_help'} as const;
  }
  if (/^(please )?(slow down|speak more slowly)( please)?$/.test(phrase)) return say('Slow down');
  if (/^(please )?(repeat|repeat that|say that again)( please)?$/.test(phrase)) return say('Say that again');
  return say(text);
}

export type VoiceMode = ReturnType<typeof useVoiceMode>;

export function useVoiceAnswer(w:Welcome, mode:VoiceMode|undefined, draft:string, setDraft:Dispatch<SetStateAction<string>>, teaching:boolean) {
  const [preview, show] = useState('');
  const [status, statusText] = useState('');
  const [listening, listen] = useState(false);
  const s=w.s, lesson=s?.workshop, offer=!!lesson?.offer;
  const pointFirst=lesson?.pointRequired && !s?.activePointing && !offer;
  const ready=!!mode?.enabled && !!lesson?.agent && !draft && !pointFirst && !teaching &&
    !w.busy && !w.playing && !w.audioPlaying && !w.audioError && !w.error && !s?.speaking &&
    s?.floorOwner==='student' && s.currentDirective.status==='completed';
  const robot=mode?.source==='robot';
  const send=useRef(w.send);
  send.current=w.send;
  const speak=mode?.speak, report=mode?.report, enable=mode?.enable;

  // Close the previous turn synchronously before playback or a new directive can start.
  useLayoutEffect(()=>{
    if (!s || !ready || !Recognition || !speak || !enable || !report) return;
    let capture:AbortController|undefined;
    let stopped=false, timer=0, deadline=0, retries=0;
    let stream:MediaStream|undefined, current:Recognizer|undefined;
    let text='', complete=false, uncertain=false;
    function release() {
      clearTimeout(timer);
      clearTimeout(deadline);
      const old=current;
      current=undefined;
      capture?.abort();
      stream?.getTracks().forEach(track=>track.stop());
      stream=undefined;
      old?.abort();
      listen(false);
      speak?.(false);
      show('');
    }
    function pause(reason:string) {
      stopped=true;
      release();
      if (text) setDraft(text);
      report?.(reason);
      enable?.(false);
    }
    function submit() {
      if (stopped || !text || !complete || document.hidden || !document.hasFocus()) return;
      if (uncertain || text.length>2000) return pause('请先核对识别结果，再点发送回答。');
      stopped=true;
      release();
      setDraft(text);
      void send.current(answerEvent(text,offer))?.then(ok=>{ if(ok) setDraft(current=>current===text?'':current); });
    }
    function fail(code:string) {
      if (code==='no-speech' && !text && retries++<2) {
        release();
        timer=window.setTimeout(begin,450);
        return;
      }
      const message = ['not-allowed','service-not-allowed','NotAllowedError'].includes(code)
        ? '麦克风或语音识别未获授权，请检查浏览器权限，或打字回答。'
        : code==='network' ? '语音识别服务连接失败，请重试或打字回答。'
        : code==='no-speech' ? '暂时没听到回答，可以重新开启语音。'
        : '未能完成识别，请检查麦克风，或用 Chrome 重试。';
      pause(message);
    }
    async function begin() {
      if (stopped || document.hidden || !document.hasFocus() || !Recognition) return;
      statusText(robot?'正在连接悟空麦克风…':'正在连接本机麦克风…');
      const active=capture=new AbortController();
      timer=window.setTimeout(()=>pause('麦克风连接超时，请检查设备。'),9000);
      try {
        const input=robot && s ? await openRobotMic(s,active.signal,()=>{
          if (!stopped && !active.signal.aborted) pause('悟空收音已中断，未自动切换麦克风。');
        }) : await navigator.mediaDevices.getUserMedia({
          audio:{echoCancellation:true, noiseSuppression:true, autoGainControl:true},video:false,
        });
        if (stopped || document.hidden || !document.hasFocus()) {
          input.getTracks().forEach(track=>track.stop());
          return;
        }
        clearTimeout(timer);
        stream=input;
        const r=current=new Recognition();
        const valid=()=>!stopped && r===current;
        r.lang='en-US';
        r.interimResults=true;
        r.continuous=true;
        r.onstart=()=>{
          if (!valid()) return;
          listen(true);
          statusText(offer?'请说 “Yes, please” 或 “No, thanks”':'请说英语 · 说完停顿后自动发送');
        };
        r.onspeechstart=()=>{
          if (!valid()) return;
          clearTimeout(timer);
          speak?.(true);
          statusText('正在听…');
        };
        r.onresult=({results})=>{
          if (!valid()) return;
          clearTimeout(timer);
          const parts=Array.from(results);
          text=parts.map(p=>p[0].transcript.trim()).join(' ').trim();
          show(text);
          speak?.(true);
          complete=parts.every(p=>p.isFinal);
          uncertain=parts.some(p=>p[0].confidence<.7);
          statusText(complete?'即将发送 · 可打字修改':'正在听…');
          if (complete && text) timer=window.setTimeout(submit,1400);
        };
        r.onerror=e=>{if (valid()) fail(e.error)};
        r.onend=()=>{
          if (!valid()) return;
          if (text && complete) submit();
          else fail(text?'incomplete':'no-speech');
        };
        deadline=window.setTimeout(()=>{if(valid()) fail(text?'incomplete':'no-speech')},35000);
        r.start(input.getAudioTracks()[0]);
      } catch(e) {
        if (stopped) return;
        if (robot) pause(e instanceof Error && /[悟空]/.test(e.message) ? e.message : '悟空收音失败，请检查连接后重试。');
        else fail(e instanceof Error ? e.name : 'capture');
      }
    }
    timer=window.setTimeout(begin,450);
    return ()=>{ stopped=true; release(); statusText(''); };
  },[ready,robot,s?.sessionId,s?.sessionVersion,offer,enable,report,speak,setDraft]);

  const hint = !voiceAvailable ? '当前浏览器无法语音作答，请用 Chrome 或打字回答。'
    : mode?.error || (!mode?.enabled ? voiceNotice : draft ? '已暂停收音 · 发送或清空文字后继续'
    : pointFirst ? '点选路线后再开口' : !ready ? '暂停收音 · 轮到你时自动开启'
    : status || '准备听你说…');
  return {preview, listening, hint};
}
