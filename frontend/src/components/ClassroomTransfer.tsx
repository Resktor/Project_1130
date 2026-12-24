import {useEffect,useRef,useState} from "react";
import {ArrowLeftRight} from "lucide-react";
import {toFriendlyMessage} from "../api/backendClient";
import {empty} from "./dynamic/widgets/WritingAtomicCard";
import {cues,headings,compose} from "./dynamic/widgets/EssayWorkshop";

type Draft=typeof empty;
type Received={id:string;time:number;draft:Draft};
type Status={online:boolean;configured:boolean;pending:boolean;delivered:boolean;incoming?:{id:string;time:number}};
const peer=document.querySelector('meta[name="tablet-agent"]')?"电脑":"平板";
const key="writing.social.v1";
async function api(method:string,body?:object){
  const r=await fetch("/api/social/transfer/"+method,{method:"POST",headers:{"X-Classroom":"social","Content-Type":"application/json"},body:JSON.stringify(body||{}),signal:AbortSignal.timeout(9500)});
  if(!r.ok)throw Error(r.status===409?"草稿已更新，请重新预览。":"传输未确认，请检查本机课堂服务。");
  return r.json();
}
export function ClassroomTransfer({draft,student,busy}:{draft:Draft;student:string;busy:boolean}){
  const dialog=useRef<HTMLDialogElement>(null);
  const [status,setStatus]=useState<Status>();
  const [preview,setPreview]=useState<Received>();
  const [error,report]=useState("");
  const [working,setWorking]=useState(false);
  const [backup,setBackup]=useState(()=>!!localStorage.getItem(key+".backup"));
  const [seen,mark]=useState(()=>localStorage.getItem(key+".seen"));
  useEffect(()=>{
    let live=true;
    let timer:number;
    async function refresh(){
      if(!document.hidden){
        try{const value=await api("status");if(live)setStatus(value);}
        catch{if(live)setStatus(undefined);}
      }
      if(live)timer=window.setTimeout(refresh,6000);
    }
    void refresh();
    return ()=>{live=false;window.clearTimeout(timer);};
  },[]);
  async function act(task:()=>Promise<void>){
    setWorking(true);report("");
    try{await task();}catch(e){
      if (e instanceof Error && e.name === "TimeoutError") {
        report("传输请求超时，请检查本机课堂服务后重试。");
      } else {
        const msg = toFriendlyMessage(e);
        if (msg) report(msg);
      }
    }
    finally{setWorking(false);}
  }
  function replace(next:Draft){
    localStorage.setItem(key+".backup",JSON.stringify({...draft,chains:{}}));
    localStorage.setItem(key,JSON.stringify(next));
    sessionStorage.removeItem("writing.robot");
    location.reload();
  }
  return <>
    <button disabled={busy} onClick={()=>{setPreview(undefined);setBackup(!!localStorage.getItem(key+".backup"));report("");dialog.current?.showModal();}}>
      <ArrowLeftRight size={16}/>无线互传{status?.incoming && seen!==status.incoming.id?" · 新稿":""}
    </button>
    <dialog className="restartLesson transferBox" ref={dialog} onCancel={e=>{if(working)e.preventDefault();}}>
      <h2>与{peer}互传课堂</h2>
      <p role="status">{!status?"正在检查连接…":!status.configured?"请检查无线配对和电脑端服务":status.online?peer+"在线 · 已加密连接":"等待"+peer+"打开课堂 · 离线可暂存"}</p>
      <p>本机正在写第 {draft.step+1} 步 · {headings[draft.step]}。发送答题内容、作文和各步掌握情况，不包含密钥、照片或机器人指令。每端只保留最新一份来稿。</p>
      <button className="primary" disabled={working||busy||!status?.configured} onClick={()=>act(async()=>{
        if(status?.pending&&!confirm("用当前进度替换尚未送达的草稿？"))return;
        setStatus(await api("send",{attempt:draft.attemptId||student,draft}));
      })}>发送到{peer}</button>
      <p>{status?.pending?"已暂存，等对方接收":status?.delivered?peer+"已收到上次发送的草稿":""}</p>
      {status?.incoming&&<button disabled={working} onClick={()=>act(async()=>{
        const item=await api("preview");if(!item)return;
        setPreview(item);mark(item.id);localStorage.setItem(key+".seen",item.id);
      })}>预览{peer}来稿 · {new Date(status.incoming.time).toLocaleString()}</button>}
      {preview&&<section>
        <b>第 {preview.draft.step+1} 步 · {headings[preview.draft.step]}</b>
        <p style={{whiteSpace:"pre-wrap",maxHeight:"22vh",overflow:"auto"}}>{[Object.values(preview.draft.reading).filter(Boolean).join(" · "),preview.draft.story,preview.draft.effect,preview.draft.texts[11]||compose(preview.draft)].filter(x=>x.trim()).join("\n")||"暂未填写"}</p>
        <button className="primary" disabled={working||busy} onClick={()=>act(async()=>{
          if(!confirm("将备份本机当前草稿并打开来稿。请先在另一端断开悟空，接续后按需重新连接。"))return;
          const item=await api("resume",{id:preview.id});
          replace({...empty,...item.draft,attemptId:item.attemptId,cue:cues[item.draft.step]});
        })}>接续这份草稿</button>
      </section>}
      {error&&<p role="alert">{error}</p>}
      <div className="actions">
        {backup&&<button disabled={working||busy} onClick={()=>act(async()=>{
          if(confirm("恢复接续前的本机草稿？当前草稿将成为备份。"))replace(JSON.parse(localStorage.getItem(key+".backup")!));
        })}>恢复本机备份</button>}
        <button disabled={working} onClick={()=>dialog.current?.close()}>关闭</button>
      </div>
    </dialog>
  </>;
}
