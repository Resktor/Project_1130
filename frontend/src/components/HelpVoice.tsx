import {useEffect, useRef, useState} from "react";

// Only a completed offer can start a single, robot-local four-second reply.
export default function HelpVoice() {
  const label = useRef<HTMLElement>(null);
  const [message, setMessage] = useState("悟空问完后，可以说「需要」或「不需要」。");
  useEffect(() => {
    const scope = label.current?.closest('[role="dialog"]');
    if (!scope) return;
    const abort = new AbortController();
    const cancel = () => abort.abort();
    const active = () => !abort.signal.aborted && !document.hidden && scope.isConnected;
    async function listen(e:Event) {
      if (!active()) return;
      setMessage("悟空正在听，请说「需要」或「不需要」。");
      const timer=window.setTimeout(()=>{
        if(active())setMessage("没听清，可以点选回答。");
        cancel();
      },14000);
      try {
        const res=await fetch("/api/social/help-voice",{method:"POST",signal:abort.signal,
          headers:{"X-Classroom":"social","X-Help-Ticket":(e as CustomEvent).detail}});
        const choice=res.ok?(await res.json()).choice:"unknown";
        if(!active())return;
        if(choice!=="yes" && choice!=="no") {
          setMessage("没听清，可以点选回答。");
          return;
        }
        const btn=scope?.querySelector<HTMLButtonElement>('button[data-choice="'+choice+'"]');
        if(btn && !btn.disabled)btn.click();
      } catch { if(active())setMessage("悟空没听清，可以点选回答。") }
      finally {clearTimeout(timer)}
    }
    window.addEventListener("writing-offer-ended",listen,{once:true});
    document.addEventListener("visibilitychange",cancel);
    window.addEventListener("pagehide",cancel);
    return ()=>{cancel();window.removeEventListener("writing-offer-ended",listen);
      document.removeEventListener("visibilitychange",cancel);window.removeEventListener("pagehide",cancel)};
  },[]);
  return <small ref={label} role="status" style={{display:"block",width:"100%"}}>{message}</small>
}
