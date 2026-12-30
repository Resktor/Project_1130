"""Keep the local workshop's teaching receipts single-use; never expose raw commands."""
import asyncio
import json
import time
from fastapi.responses import JSONResponse,Response
from app import social
from app.agent.skills.adaptive import tablet_output
from course_cues import Cue
from course_player import Performance
from course_link import foreground


class WritingLink:
    def __init__(self,folder,peer):
        self.folder=folder
        self.peer=peer
        self.connected=False
        self.passage=None
        self.generation=0

    async def observe(self,request,response):
        raw=b"".join([block async for block in response.body_iterator])
        self.generation+=1
        self.passage=None
        try:
            req=json.loads(await request.body())
            props=json.loads(raw)["widgetProps"]
            key=props.get("passCue") or props.get("cue")
            if (self.connected and req.get("unitId")=="unit-3" and
                    req.get("trigger")=="writing_review" and key in social.lines):
                self.passage=(key,time.monotonic()+8)
        except (ValueError,AttributeError,TypeError,KeyError):
            pass
        return Response(content=raw,status_code=response.status_code,headers=dict(response.headers))

    async def reply(self,request,call_next):
        if (request.method!="POST" or request.headers.get("origin")!=tablet_output.ORIGIN
                or request.headers.get("x-classroom")!="social" or not foreground.is_set()
                or not self.peer or self.peer!=tablet_output.paired_endpoint()):
            return JSONResponse({},status_code=403)
        raw=request.url.path.split("/")[-1]
        if raw=="connect":
            self.connected=False
            self.passage=None
            self.generation+=1
            result=await call_next(request)
            self.connected=result.status_code==200
            return result
        key="pass_story" if raw=="reading-passed" else raw.removeprefix("teach-")
        feedback=request.headers.get("x-writing-feedback","")
        if (not self.connected or not self.passage or self.passage[0]!=key
                or time.monotonic()>self.passage[1] or not (raw.startswith("teach-") or raw=="reading-passed")
                or request.query_params.get("output")!="robot" or request.query_params.get("standalone")!="false"
                or await request.body() or feedback not in {"first","guided","revised","breakthrough","mistake","retry"}):
            return JSONResponse({"detail":"No pending classroom cue"},status_code=409)
        self.passage=None
        gen=self.generation
        def live():
            return (foreground.is_set() and self.connected and gen==self.generation
                    and self.peer==tablet_output.paired_endpoint())
        try:
            volume=int(request.query_params.get("volume","0"))
            if not 0<volume<=100:
                raise ValueError()
        except ValueError:
            return JSONResponse({},status_code=409)
        cue=Cue("smile", recording=key, writing=key,event=feedback)
        result=await asyncio.to_thread(Performance(self.folder,cue,live,volume=min(volume,25)).play)
        completed=result.get("motions",[])
        channels=dict(motion=next(iter(completed),None),
                      face=result.get("expression") if result.get("face")=="completed" else None,
                      voice=key if result.get("voice")=="completed" else None)
        ok=not result.get("reason") and channels["face"] and channels["voice"]
        return JSONResponse(dict(state="completed" if ok else "partial",channels=channels,
             plannedMotions=result.get("planned",[]),motions=completed,
             finished=[*completed,*[x for x in (channels["face"],channels["voice"]) if x]],
             motionPaused=bool(result.get("reason")),deviceError=not bool(ok)))
