"""Automatic P0 delivery after a committed course transition. No polling side effects."""
import asyncio
import logging
import threading

from app import classroom_auth, wifi_robot, social, wukong_transport
from app.agent.skills.adaptive import device_receipts as ledger, tablet_output
from app.agent.skills.adaptive.api import lookup
from course_cues import plan
from course_player import Performance, ready, battery_ok

log=logging.getLogger(__name__)
foreground=threading.Event()


class Link:
    def __init__(self, output, peer):
        self.output=output
        self.peer=peer
        self.preferences={}
        self.pending=set()
        self.serial=asyncio.Lock()
        self.current=None

    def check(self):
        if not self.peer or self.peer!=tablet_output.paired_endpoint() or not foreground.is_set():
            return {"state":"inactive"}
        if not wukong_transport.device_lock.acquire(False):
            return {"state":"busy"}
        try:
            caps=wifi_robot.exchange("/capabilities")
            actions={a["id"] for a in caps.get("actions",[]) if a.get("unsafe") is False}
            faces={e["id"] for e in caps.get("expressions",[])}
            power=wifi_robot.exchange("/battery")
            pose=wifi_robot.exchange("/classroom-pose")
            return {"state":"ready", "powerOK":battery_ok(power), "battery":power.get("percent"),
                    "poseOK":ready(pose), "blocked":pose.get("blocked"),
                    "pending":(self.output.folder.parent/"p0-motion-pending").exists(),
                    "actions":sorted(actions & (set(social.HEAD.values())|{"011_1_1"})),
                    "faces":sorted(k for k,v in social.EXPRESSIONS.items() if v in faces)}
        finally:
            wukong_transport.device_lock.release()

    def live(self, request, owner, sid, version, generation, closing=False):
        try:
            if (not foreground.is_set() or self.output.generation!=generation
                    or self.current!=(sid,version) or not self.output.active or not self.peer
                    or self.output.active!=classroom_auth.token(request)
                    or self.peer!=tablet_output.paired_endpoint() or classroom_auth.namespace(request)!=owner):
                return False
            runtime=request.app.state.runtime
            if closing:
                state=lookup(runtime,sid,owner)
                snap=state["snapshot"]
                return (state["version"]==version and state["status"]=="completed" and
                        bool(snap.get("graded")) and not snap.get("quiet") and
                        not snap.get("speaking") and snap["mandatory_done"]==snap["mandatory_total"])
            tablet_output.live_question(runtime,sid,version,owner)
            return True
        except Exception:
            return False

    def after(self,request,owner,view,event):
        if not self.output.active or self.output.active!=classroom_auth.token(request):
            return
        sid,version=view["id"],view["version"]
        runtime=request.app.state.runtime
        self.current=(sid,version)
        closing=view["status"]=="completed" and event=="answer"
        if (event not in ("start","next","change","help","answer") or
                (not closing and view["status"]!="running") or view.get("quiet") or
                not self.live(request,owner,sid,version,self.output.generation,closing)):
            return
        snap=lookup(runtime,sid,owner)["snapshot"]
        cue=plan(snap,event,self.preferences)
        if not cue:
            return
        # A durable unique claim precedes *any* network activity. A retry,
        # duplicate response, reload or application restart cannot replay it.
        ledger.claim(runtime,sid,version,0,closing=closing)
        args=request,owner,sid,version,self.output.generation,cue,closing
        task=asyncio.create_task(self.run(*args))
        self.pending.add(task)
        task.add_done_callback(self.pending.discard)

    async def run(self,request,owner,sid,version,generation,cue,closing):
        runtime=request.app.state.runtime
        result={}
        def current():
            return self.live(request,owner,sid,version,generation,closing)
        try:
            async with self.serial:
                if current():
                    player=Performance(self.output.folder,cue,current)
                    result=await asyncio.to_thread(player.play)
        except Exception as exc:
            result={"reason":type(exc).__name__}
        finally:
            try:
                ledger.finish(runtime,sid,version,bool(cue.recording or cue.line),
                              {**result,"course":True},closing=closing)
            except Exception as exc:
                log.warning("Unable to record course receipt: %s",type(exc).__name__)

    def manual(self,request,owner,sid,version,snap,voice,previous,wav):
        # A replay is strictly media only. A first explicit reading after
        # connecting mid-exercise can consume that question's course plan.
        self.current=(sid,version)
        generation=self.output.generation
        if voice:
            self.preferences[snap["track"]]=voice
            if voice in ("heart","emma"):
                self.preferences["english"]=voice
        def current():
            return self.live(request,owner,sid,version,generation)
        if not current():
            return {}
        if not previous and voice and not snap.get("graded") and not snap.get("feedback"):
            cue=plan(snap,"start",self.preferences)
            if cue:
                return {**Performance(self.output.folder,cue,current).play(),"course":True}
        return tablet_output._play(snap["robot"]["expression"],wav)
