"""P0 transport. The existing course owns the plan and the guarded gesture executor."""
import io
from array import array
import os
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app import audio_output, social, speaking_robot, wifi_robot, wukong_transport
from app.agent.skills.adaptive import voice_bank
from app.speaking_cache import validate
from course_cues import HEAD, ARMS


def ready(pose):
    angles = pose.get("angles", {})
    return (pose.get("ok") is True and pose.get("blocked") is False
            and pose.get("busy") is False and pose.get("cachedAngles") is False
            and pose.get("posture") == "STAND"
            and pose.get("okPhase") in ("verified","idle","shoulderVerified","recovered")
            and pose.get("fallDetected",False) is False and pose.get("fallen",False) is False
            and all(pose.get(k) is True for k in ("nonDumpReadV1","boundedPraise","lessonArmsV2","lessonHeadV1"))
            and social.supports_ok(pose) and social.arm_profile(pose)[0]=="shoulder"
            and all(abs(angles[k]-{"1":150,"3":90}.get(k,120))<=2 for k in social.JOINTS))


def battery_ok(power):
    return (power.get("charging") is False and type(power.get("percent")) is int
            and 20<=power["percent"]<=100)


def idle(state):
    return state.get("ok") is True and state.get("actionPlaying") is False and state.get("currentActionIds")==[]


def padded(data, lead_ms=1000):
    audio=io.BytesIO()
    with wave.open(io.BytesIO(data)) as src:
        if src.getparams()[:3]!=(1,2,16000) or not 1600<=src.getnframes()<=560000:
            raise ValueError("format")
        pcm=src.readframes(src.getnframes())
        if len(pcm)!=2*src.getnframes():
            raise ValueError("truncated")
        if type(lead_ms)!=int or not 1000<=lead_ms<=2350:
            raise ValueError("invalid pre-roll")
        with wave.open(audio,"wb") as dst:
            dst.setparams(src.getparams())
            dst.writeframes(bytes(32*lead_ms)+pcm)
    return audio.getvalue()


def alignment(data, motion):
    """Pre-roll and expression offset, in ms, for this paired P0 bridge.

    The motor worker starts after its own checks. On-device, the last wave's
    first motor write occurred 1964 ms after track creation. Align recorded
    speech with that worker rather than with the tablet's HTTP dispatch.
    Preserve every sample and do not shorten the cold-start margin.
    """
    if not data or motion not in HEAD | ARMS:
        return 1000, 0
    with wave.open(io.BytesIO(data)) as src:
        if src.getparams()[:3]!=(1,2,16000):
            raise ValueError("format")
        samples=array("h",src.readframes(min(src.getnframes(),8000)))
    onset=next((i//16 for i,v in enumerate(samples) if abs(v)>130),0)
    if motion in ARMS:
        return max(1000,2060-onset), 1880
    # For a short head gesture the neutral first frame takes less time.
    return max(1000,1510-onset), 1370


def recording(folder,cue,volume=18):
    if cue.recording:
        if cue.recording not in social.lines or not cue.recording.replace("_","").isalnum():
            raise ValueError("not a course recording")
        path=Path(folder).parent/"web"/"social"/(cue.recording+".wav")
    elif cue.line and cue.voice:
        path=Path(folder)/"robot"/voice_bank.clip_path(cue.voice,cue.line)
    else:
        return None
    return validate(path.read_bytes())


class Performance:
    def __init__(self,folder,cue,live,exchange=None,volume=18):
        self.volume=volume
        self.folder,self.cue,self.live=Path(folder),cue,live
        self.exchange=exchange or wifi_robot.exchange
        self.pending=self.folder.parent/"p0-motion-pending"
        self.result={"face":"not_sent","voice":"not_sent" if cue.line or cue.recording else "silent",
                     "planned":[],"motions":[],"returned":[],"timing":{}}
        self.start=time.monotonic()
        self.jobs={}
        self.started=False
        self.active=False

    def mark(self,label):
        self.result["timing"][label]=round((time.monotonic()-self.start)*1000)

    def play(self):
        if not wukong_transport.device_lock.acquire(blocking=False):
            return {**self.result,"reason":"busy"}
        try:
            with ThreadPoolExecutor(max_workers=5) as self.pool:
                try:
                    self.perform()
                except Exception as err:
                    self.result.setdefault("reason",type(err).__name__)
                finally:
                    for channel,future in self.jobs.items():
                        self.result[channel]=future.result()
        finally:
            wukong_transport.device_lock.release()
        return self.result

    def reads(self,*paths):
        requests=[self.pool.submit(self.exchange,"/"+key) for key in paths]
        return [q.result() for q in requests]

    def perform(self):
        if not self.live():
            self.result["reason"]="inactive"
            return
        raw_audio=recording(self.folder,self.cue)
        health,state,caps,pose,power=self.reads("health","status","capabilities","classroom-pose","battery")
        if (not health.get("ok") or health.get("service")!="wukong-agent" or
                not idle(state) or state.get("audioPlaying") is not False):
            self.result["reason"]="busy_or_offline"
            return
        face,sequence=self.cue.response(pose,self.exchange)
        self.result.update(expression=face,planned=list(sequence))
        self.faces={e["id"] for e in caps.get("expressions",[])}
        self.actions={a["id"] for a in caps.get("actions",[]) if a.get("unsafe") is False}
        self.face=face
        if social.EXPRESSIONS.get(face) not in self.faces:
            self.face=social.FACE_BACKUP.get(face)
        if social.EXPRESSIONS.get(self.face) not in self.faces:
            self.result["reason"]="unsupported_expression"
            self.face=None
        else:
            self.result["expression"]=self.face
        can_move=(ready(pose) and battery_ok(power) and not self.pending.exists()
                  and not speaking_robot.motion_fault.is_set() and os.getenv("WUKONG_PAUSE_MOTION")!="1")
        if len(sequence)>2 or any(key not in HEAD|ARMS for key in sequence):
            can_move=False
        first=sequence[0] if can_move and sequence else None
        if first in HEAD and ("011_1_1" if first=="nod" else social.HEAD[first]) not in self.actions:
            first=None
        lead,self.face_offset=alignment(raw_audio,first)
        self.wav=padded(audio_output.scale(raw_audio,self.volume),lead) if raw_audio else None
        self.result["timing"]["lead_ms"]=lead if raw_audio else 0
        if not sequence or not can_move:
            if sequence:
                self.result["reason"]="protection"
            self.media()
            return
        for index,key in enumerate(sequence):
            if index:
                # Never overlap movements. Only proceed after all initial receipts and return checks.
                if any(job.result()!="completed" for job in self.jobs.values()) or not self.live():
                    self.result["reason"]="incomplete_first"
                    break
            if not self.gesture(key,index):
                if not self.started and not index and not self.pending.exists() and self.live():
                    self.media()
                break

    def transmit(self,channel,path,payload):
        try:
            if channel=="face" and self.wav and self.face_offset:
                time.sleep(max(0,self.sent+self.face_offset/1000-time.monotonic()))
                if self.jobs["voice"].done():
                    return "not_sent"
            if not self.live():
                return "not_sent"
            self.mark(channel+"_sent")
            receipt=self.exchange(path,payload)
            self.mark(channel+"_reply")
            if receipt.get("ok") is True and receipt.get("result")=="completed":
                return "completed"
        except Exception:
            pass
        return "unconfirmed"

    def media(self):
        if self.started or not self.live():
            return
        self.started=True
        self.sent=time.monotonic()
        if self.wav:
            self.jobs["voice"]=self.pool.submit(self.transmit,"voice","/play-audio",self.wav)
            # Begin the independent readbacks sooner for movements. The same
            # battery/stance/idle checks must still pass before dispatch.
            time.sleep(.32 if self.face_offset else .48)
            state,pose,power=self.reads("status","classroom-pose","battery")
            if not idle(state) or state.get("audioPlaying") is not True:
                self.result["reason"]="onset_unconfirmed"
                return
            self.active=ready(pose) and battery_ok(power)
            self.mark("onset_checked")
            time.sleep(max(0,self.sent+1.13-time.monotonic()))
            if self.jobs["voice"].done() or time.monotonic()-self.sent>2.25:
                self.result["reason"]="late"
                self.active=False
                return
        else:
            self.active=True
        if self.face and self.live():
            data=dict(action="none",expression="play_expression",expressionId=social.EXPRESSIONS[self.face],loopCount=1)
            self.jobs["face"]=self.pool.submit(self.transmit,"face","/command",data)

    def gesture(self,key,index):
        raw=social.HEAD.get(key)
        # Approved factory makeNods(1) profile for the semantic nod. 011 has a 108° frame.
        action="011_1_1" if key=="nod" else raw
        if raw and action not in self.actions:
            self.result["reason"]="unsupported_action"
            self.result.setdefault("unsupported", []).append(key)
            return False
        if action:
            self.result.setdefault("presets", []).append(action)
        index_name="move"+str(index)
        sent=False

        def guarded(path,payload=None):
            nonlocal sent
            if path!="/command":
                value=self.exchange(path,payload)
                if path=="/classroom-pose" and not ready(value):
                    raise ValueError("Unstable")
                if path=="/status" and (not idle(value) or value.get("audioPlaying") is not False):
                    raise ValueError("Busy")
                return value
            if sent or not self.live() or self.pending.exists():
                raise ValueError("Stale")
            if not index and (not self.active or "face" not in self.jobs or
                              (self.wav and (self.jobs["voice"].done() or time.monotonic()-self.sent>2.3))):
                raise ValueError("Not synchronized")
            if raw:
                if payload!={"action":"play_action","expression":"none","actionId":raw}:
                    raise ValueError("Mismatched cue")
                payload={**payload,"actionId":action}
            elif payload!={"action":"classroom_arm","gesture":social.ACTIONS[key]}:
                raise ValueError("Mismatched gesture")
            self.pending.touch(exist_ok=False)
            sent=True
            self.mark(index_name+"_sent")
            reply=self.exchange(path,payload)
            self.mark(index_name+"_reply")
            return reply

        status={}
        speaking_robot.gesture_job(guarded,key,status,self.media if not index else lambda:None)
        if not sent or status.get("motion")!="completed" or status.get("poseVerified") is not True:
            self.result["reason"]="unconfirmed_motion" if sent else "motion_paused"
            return False
        self.pending.unlink()
        self.result["motions"].append(key)
        self.result["returned"].append({k:v for k,v in status.items()
                                        if k in ("poseVerified","bodyMaxDelta","shoulderDegrees","shoulders")})
        return True
