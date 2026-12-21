"""Social Media writing scene. No student data is persisted here."""
import http.client
import io
import wave
import concurrent.futures
from concurrent.futures import ThreadPoolExecutor
import os
import re
import threading
import secrets
import time
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from .schemas import Draft
from .writing_dialogue import Dialogue, decide, SupportInput, decide_support
from .workshop import guidance, SOCIAL

from .kb_service import KB_PATH, load_kb
from . import usb_robot, audio_output, wukong_transport
from .wifi_robot import exchange
from fastapi import Query

router = APIRouter(prefix="/api/social")
from . import writing_vision
router.include_router(writing_vision.router)
resource = load_kb("unit-3")
lines = resource["lines"]
lock = wukong_transport.device_lock


@router.get("")
def lesson():
    return resource


@router.get("/virtual-plan/{cue}")
def virtual_plan(cue: str, event: str = Query(default="", max_length=32)):
    """Read-only preview of teaching_response() for local virtual Wukong demo mode.
    Never touches hardware lock, pose checks, or physical device dispatch."""
    correction = cue.startswith("corrected-")
    if cue == "reading-passed":
        prompt = "pass_story"
    elif cue.startswith(("teach-", "corrected-")):
        prompt = cue.split("-", 1)[1]
    else:
        prompt = cue
    if prompt not in lines:
        raise HTTPException(404, "未知教学提示")
    is_teaching = cue == "reading-passed" or cue.startswith(("teach-", "corrected-"))
    if is_teaching:
        actions = ["nod", "smile"] if correction else teaching_response(prompt, event or None)
    else:
        gesture = GESTURES.get(prompt)
        actions = [gesture] if gesture else []
    motion = next((x for x in actions if x in MOTIONS), None)
    face = next((x for x in actions if x in EXPRESSIONS), None)
    motion_part = "head" if motion in HEAD else ("arm" if motion else None)
    return {
        "cue": cue,
        "prompt": prompt,
        "event": event,
        "actions": actions,
        "motion": motion,
        "motionPart": motion_part,
        "face": face,
        "audioUrl": f"/social/{prompt}.wav",
        "text": lines[prompt],
    }


class HelpReply(BaseModel):
    section: Literal[1,2,3,5,6,7,8,10]
    answer: str = Field(max_length=160)
    first: str = Field(default="",max_length=160)
    context: list[str] = Field(default_factory=list,max_length=2)
    retry: bool = False
    dialogue: Dialogue | None = None


@router.post("/support")
async def support(item: SupportInput):
    return await decide_support(item)


@router.post("/guidance")
async def check_guidance(reply: HelpReply):
    if reply.dialogue:
        return await decide(reply.section, reply.answer.strip(), reply.dialogue)
    issue = guidance(**reply.model_dump(exclude={"dialogue"}))
    cue = issue or ("returning" if reply.first else "return_ok" if reply.section==7 else "contrast")
    return {"accepted":issue is None, "cue":cue,
            "corrected":not issue and reply.retry}


def suggestion(d: Draft) -> str:
    if d.marks - {1, 3, 7, 9}:
        return "extra"
    for index, cue in [(3, "topic"), (1, "people"), (7, "scope"), (9, "length")]:
        if index not in d.marks:
            return cue
    if d.phase == "read":
        return "story"
    if not d.story.strip():
        return "story"
    if not d.effect.strip():
        if re.search(r"群|微信|消息|chat|messag", d.story, re.I):
            return "chat"
        if re.search(r"手机|刷屏|低头|phone|scroll", d.story, re.I):
            return "phone"
        return "detail"
    if d.phase=="story":
        if d.effect.strip()==d.story.strip():
            return "retell"
        if not SOCIAL.search(d.effect):
            return "off_topic"
    if d.phase == "story" or not d.stance:
        return "draft"

    s = d.sentence.strip().lower()
    if len(re.findall("[a-z]+", s)) < 5 or re.search("[一-鿿]", s):
        return "english"
    if not re.search(r"social (?:media|networks?|platforms?|networking)|wechat|tiktok", s):
        return "subject"
    if not re.search(r"college|universit|undergrad|campus", s):
        return "student"
    if not re.search(r"social li|socializ|socialis|friend|peer|classmate|bond|relati|communicat|talk|chat|connect|touch|interact|conversation|face.to.face|closer|lonel|isolat", s):
        return "relation"
    positive = re.search(r"help|closer|strengthen|easier|stay|maintain|keep|improv|enhanc|positiv|benefi|build|deepens?|support|bring|promote|encourage|make friends|increase", s)
    negative = re.search(r"harm|less\b|weaken|reduc|limit|fewer|decreas|apart|negativ|damag|hurt|isolat|lonel|replace|distract|harder|undermin|prevent|discourage|avoid|worsen|cost of", s)
    if d.stance == "both" and not (positive and negative):
        return "balance"
    if not (positive or negative):
        return "direction"
    if d.stance == "positive" and not positive:
        return "positive"
    if d.stance == "negative" and not negative:
        return "negative"
    if not s.endswith((".", "!")):
        return "punct"
    return "ready"


# Only observable interaction events warrant a physical gesture.
ACTIONS = {"left_invite":"left_invite", "ok_sign": "ok_home", "arm_hello": "hello", "arm_praise": "praise", "arm_invite": "invite"}
HEAD = {"nod": "011", "tilt": "038", "soft_nod":"speakingAct2", "listen_tilt":"speakingAct3", "shake":"037"}
LESSON_GESTURES = {"invite_example": "action_014",
                   "wow": "action_004", "goodbye": "action_016"}
SDK_GESTURES = {**HEAD, **LESSON_GESTURES, "thumbs_up": "action_005", "raise_hand": "017", "short_wave": "random_short4"}
# Select a substitute only before sending any motion, never after a lost receipt.
OPTIONAL_MOTION = {"raise_hand": "arm_invite", "short_wave": "arm_invite"}
MOTIONS = ACTIONS.keys() | SDK_GESTURES.keys()
EXPRESSIONS = {"smile": "emo_007", "thinking": "thinking_2", "blink": "codemao20",
               "clever": "emo_029", "grin": "emo_016",
               "curious": "codemao13", "energized": "codemao10", "reader_glasses": "emo_032",
               "reflect": "w_basic_0010_1", "cool": "emo_027",
               "listening_blink":"001blink", "surprise":"codemao8", "determined":"codemao11",
               "expectant":"codemao18", "heart":"codemao19", "proofread":"emo_031"}
# These optional faces come from the vendor catalogue. Resolve against the live
# device before sending a single command; a timeout must never trigger a replay.
FACE_BACKUP = {"listening_blink":"blink", "surprise":"clever", "determined":"energized",
               "expectant":"curious", "heart":"grin", "proofread":"reader_glasses",
               "curious":"thinking", "reflect":"blink", "reader_glasses":"thinking",
               "energized":"smile", "cool":"grin"}
# Keys describe the *next* task, so pass_point acknowledges the preceding example analysis.
PRAISE = {
    "pass_story": ("nod", "smile"),
    "pass_draft": ("nod", "blink"),
    "pass_ready": ("thumbs_up", "smile"),
    "pass_model": ("arm_invite", "blink"),
    "pass_point": ("thumbs_up", "clever"),
    "pass_example": ("arm_invite", "blink"),
    "pass_explain": ("nod", "smile"),
    "pass_solo": ("thumbs_up", "grin"),
    "pass_identify": ("thumbs_up", "smile"),
    "pass_ending": ("thumbs_up", "clever"),
    "pass_revise": ("arm_invite", "smile"),
    "pass_guide": ("nod", "smile"),
    "pass_fixed": ("nod", "blink"),
    "finish": ("arm_hello", "smile"),
    "start": ("arm_hello", "smile"),
}
TRANSITIONS = {"reading-passed": "pass_story", "teach-outline": "outline",
               **{"teach-" + k: k for k in PRAISE if k.startswith("pass_") and k not in {"pass_guide", "pass_fixed"}}}
GESTURES = {
    "label_fix": "thinking", "tag_again": "thinking",
    "posture_tilt": "smile",
    "start": "smile", "logic": "thinking", "offer": "blink",
    "look_away": "blink", "ending": "thumbs_up", "finish": "smile",
}

# The browser reports the learning event, never a motor ID. The server owns
# the allowlist, pose checks, expression fallback and receipt handling.
READING_FACES = {"clue_topic": "reader_glasses", "clue_people": "blink",
                 "clue_scope": "curious", "clue_length": "reader_glasses"}
READER = {*READING_FACES, "topic", "people", "scope", "length", "detail", "read_help", "story", "chat", "draft", "outline", "model", "point",
          "example", "explain", "solo", "identify", "ending", "revise", "reason",
          "contrast", "phrases", "logic", "review_task", "review_logic", "returning"}


def reader_face(prompt):
    if prompt in READING_FACES:
        return READING_FACES[prompt]
    if prompt == "returning":
        return "smile"
    if prompt in {"topic","people","scope","length","read_help","model","identify","revise"}:
        return "reader_glasses"
    if prompt in {"reason","explain","logic","contrast"}:
        return "curious"
    if prompt in {"story","example","solo","point"}:
        return "reflect"
    return "thinking" if prompt.startswith("review_") else "blink"


def teaching_response(prompt, event):
    """Choose a single movement and face for a new teaching turn."""
    if event == "chest":
        # The child's hand can still be in contact with the robot.
        return [reader_face(prompt)]
    if event in {"reader", "question"} and prompt in READER:
        if prompt == "returning":
            return ["nod", "smile"]
        if event == "question":
            return ["raise_hand", reader_face(prompt)]
        if prompt in READING_FACES or prompt in {"phrases","review_task","review_logic","revise"}:
            return ["arm_invite", reader_face(prompt)]
        return ["tilt", reader_face(prompt)]
    if prompt in PRAISE:
        if prompt in {"finish", "start"}:
            return list(PRAISE[prompt])
        if event == "breakthrough" and prompt in {"pass_solo", "pass_identify"}:
            return ["arm_praise", "energized"]
        if event in {"revised", "breakthrough"}:
            return ["nod", "clever"]
        if event == "guided":
            return ["nod", "smile"]
        if event == "first":
            # Reserve a big success signal for completing an argument unaided.
            return {
                "pass_ready": ["nod", "smile"],
                "pass_point": ["nod", "clever"],
                "pass_ending": ["nod", "grin"],
                "pass_draft": ["nod", "smile"],
                "pass_model": ["arm_invite", "reader_glasses"],
                "pass_example": ["arm_invite", "reflect"],
                "pass_identify": ["thumbs_up", "cool"],
                "pass_revise": ["arm_invite", "reader_glasses"],
            }.get(prompt, list(PRAISE[prompt]))
        return list(PRAISE[prompt])
    if event == "draft":
        return ["tilt", "thinking"]
    if prompt == "offer":
        return ["tilt", "blink"]
    if prompt == "look_away":
        return ["short_wave", "blink"]
    if prompt == "posture_tilt":
        return ["tilt", "smile"]
    if event == "retry":
        return ["tilt", "blink"]
    if event == "mistake":
        reread = prompt in {"label_fix", "tag_again", "retry_model", "people", "topic",
                            "length", "scope", "revise_length", "review_topic"}
        return ["arm_invite", "reader_glasses" if reread else "thinking"]
    if prompt in {"returning", "return_ok", "ready", "done"}:
        return ["nod", "smile"]
    if prompt in {"logic", "contrast", "reason", "more_detail", "detail_again"}:
        return ["tilt", "curious"]
    if prompt in READER:
        return ["arm_invite", reader_face(prompt)]
    return ["arm_invite", "thinking"]


# The two official resets have a different arm position from standUp().
# In that position only use catalogued SDK actions, never a relative shoulder move.
RESET_ARMS = {"1": 130, "2": 168, "3": 110, "4": 70}
# 017 finished outside the reset stance on hardware. Do not dispatch it from that stance.
RESET_ACTIONS = {"arm_hello": "short_wave", "arm_invite": "nod", "raise_hand": "nod", "arm_praise": "thumbs_up"}
JOINTS = tuple(map(str, (*range(1, 11), 14)))


def leg_issue(angles):
    outside = [f"{j} 号 {angles[str(j)]}°" for j in range(5, 11) if abs(angles[str(j)] - 120) > 6]
    return ("腿部关节 " + "、".join(outside) + "，课堂范围 114°–126°。动作暂停，请检查站姿") if outside else ""


def recovery_legs_allowed(a):
    # Match the bridge's RecoveryPose.eligible mirrored exception for 008 only.
    return not leg_issue(a) or (
        116 <= a["14"] <= 124 and 113 <= a["5"] <= 114 and 126 <= a["8"] <= 127
        and 114 <= a["6"] <= 120 and 120 <= a["9"] <= 126
        and 118 <= a["7"] <= 122 and 118 <= a["10"] <= 122
        and all(abs(a[str(j)] + a[str(j+3)] - 240) <= 1 for j in range(5, 8))
    )


def arm_profile(pose):
    angles = pose["angles"]
    if pose.get("ok") is False:
        return None, "未获取到站姿"
    if pose.get("busy") and pose.get("cachedAngles"):
        return None, "悟空正在动作或回位，暂不执行新动作，请等回位完成"
    if pose.get("blocked"):
        if pose.get("okPhase") == "verifyRecovery" and pose.get("bodyResetV2"):
            return None, f"复位已应答，回位待核对（腰部 {angles.get('14','—')}°）。点「恢复手势」仅复查，不移动"
        if pose.get("okPhase") in {"recovering", "recoveryFailed"}:
            return None, "上次复位未确认，已暂停关节动作。请检查站姿和双臂，勿重复起立"
        return None, "关节保护已锁定，请检查站姿和手臂，勿重复起立"
    if pose.get("busy"):
        return None, "悟空正在执行动作，已暂停手势"
    if pose.get("posture") != "STAND":
        return None, "等待悟空站稳"
    if issue := leg_issue(angles):
        return None, issue
    if abs(angles["14"] - 120) > 10:
        return None, f"腰部偏离中位（当前 {angles['14']}°，允许 110°–130°），已暂停手势"
    if all(abs(angles[k]-v)<=1 for k,v in zip(("1","2","3","4"),(159,120,124,112))) and angles["14"] in range(126,129):
        return None, "点赞后手臂未归位，请停止操作并检查悟空"
    if 110 <= angles["1"] <= 165 and 105 <= angles["2"] <= 135:
        return "shoulder", ""
    if (pose.get("ok") is True and pose.get("armProfile") == "wide-v3"
            and all(abs(angles[k] - v) <= 4 for k, v in RESET_ARMS.items())):
        return "sdk", ""
    if pose.get("armProfile") == "wide-v3" and angles["2"] > 135:
        return None, "手臂未回到课堂起始位置，已暂停动作。请检查双臂，勿连续复位"
    return None, "手臂位置未通过检查，动作已暂停"


def supports_ok(pose):
    angles = pose.get("angles", {})
    return (pose.get("officialOkV6") is True and pose.get("armProfile") == "wide-v3"
            and pose.get("ok") is True and all(type(angles.get(j)) is int for j in JOINTS)
            and any(all(abs(angles[j]-home.get(j,120))<=4 for j in JOINTS)
                    for home in (RESET_ARMS, {"1":150, "3":90}))
            and arm_profile(pose)[0] in {"sdk","shoulder"})


# Only use a two-motion response at a specific learning milestone.
# A cue names the next task. The event describes how the previous one went.
COMBINATIONS = {
    ("pass_draft", "guided"): ("nod", "reflect", "tilt"),
    ("pass_explain", "first"): ("nod", "curious", "invite_example"),
    ("pass_identify", "first"): ("thumbs_up", "cool", "nod"),
    **{("finish", event): ("nod", "grin", "goodbye")
       for event in ("first", "guided", "revised", "breakthrough")},
}


def lesson_response(prompt, event, pose, profile, transport):
    plan = movement_response(prompt, event, pose, profile, transport)
    if not pose.get("lessonFacesV1") or event == "chest":
        return plan
    if pose.get("lessonArmsV2"):
        if prompt in {"people", "length"} and event == "mistake" and profile:
            return ["listen_tilt", "reader_glasses"]
        if event == "retry":
            return ["listen_tilt", "listening_blink"] if profile else ["listening_blink"]
        if prompt == "retry_model":
            return ["tilt", "reflect"] if profile else ["reflect"]
        if prompt == "repeat_example":
            return ["listen_tilt", "thinking"] if profile else ["thinking"]
        if prompt == "pass_model" and profile:
            return ["soft_nod", "reader_glasses"]
        if prompt == "pass_ending" and event == "revised" and profile:
            return ["nod", "grin"]
        if profile == "shoulder" and accent_ready(pose):
            if prompt == "pass_identify" or (prompt == "pass_solo" and event == "breakthrough"):
                return ["arm_praise", "cool" if event == "first" else "surprise"]
            if prompt == "pass_solo" and event == "revised":
                return ["arm_praise", "energized"]
            if prompt == "pass_explain":
                return ["left_invite", "curious"]
            if prompt == "pass_revise":
                return ["left_invite", "proofread"]
            if prompt == "label_fix":
                return ["soft_nod" if event != "mistake" else "tilt", "reader_glasses"]
            if prompt == "pass_point" and event == "revised":
                return ["left_invite", "clever"]
            if prompt == "finish":
                return ["arm_hello", "heart"]
    face = classroom_face(prompt, event)
    return [face if face and item in EXPRESSIONS else item for item in plan]


def accent_ready(pose):
    return (pose.get("lessonArmsV2") is True and pose.get("cachedAngles") is False
            and supports_ok(pose) and all(abs(pose["angles"][j] - {"1":150,"3":90}.get(j,120)) <= 3 for j in JOINTS))


def body_reset_start(a):
    # Keep in sync with the bridge's RecoveryPose.bodyResetStart.
    def near(target):
        return all(abs(a[j]-target.get(j,120)) <= 1 for j in JOINTS if j != "14")
    return ((near({"1":150,"3":90}) and (a["14"] in (103,108) or 110 <= a["14"] <= 116))
            or (near(RESET_ARMS) and 110 <= a["14"] <= 130))


def recover_gestures(transport, usb):
    start = transport("/classroom-pose")
    v2 = start.get("bodyResetV2") is True and start.get("recoveryPreflightV2") is True
    verify = v2 and start.get("blocked") is True and start.get("okPhase") == "verifyRecovery"
    if (start.get("officialOkV6") is not True or start.get("recoverForLesson") is not True
            or start.get("ok") is not True or start.get("busy") is not False
            or start.get("posture") != "STAND" or (start.get("blocked") is not False and not verify)):
        raise HTTPException(409, "请检查机身版本、站姿和关节状态，未发送指令")
    recovery = {"confirm":"clear-floor"}
    if start.get("recoveryPreflightV2"):
        a = start.get("angles") or {}
        if start.get("cachedAngles") is not False or not all(type(a.get(k)) is int and 1 <= a[k] <= 239 for k in JOINTS):
            raise HTTPException(409, "未读到完整实时站姿，未发送复位指令")
        if verify:
            recovery["mode"] = "verify-only"
        elif accent_ready(start):
            # No movement when already ready, including on earlier bridges.
            for _ in range(2):
                time.sleep(.35)
                sample = transport("/classroom-pose")
                if not accent_ready(sample) or any(abs(sample["angles"][j]-a[j])>2 for j in JOINTS):
                    raise HTTPException(409, "站姿发生变化，未发送复位指令")
            return dict(state="ready",armMode="shoulder",okReady=True,fullReady=True,readOnly=True)
        elif (v2 or (start.get("bodyResetV1") is True and a["14"] == 103)) and body_reset_start(a):
            recovery["mode"] = "body-reset"
        elif not 110 <= a["14"] <= 130:
            raise HTTPException(409, f"当前腰部 {a['14']}°，超出机身复位范围，未发送指令")
        elif not recovery_legs_allowed(a):
            raise HTTPException(409, leg_issue(a) + "。当前不满足机身复位条件，未发送指令")
    status = transport("/status")
    if not status.get("ok") or status.get("actionPlaying") is not False or status.get("audioPlaying"):
        raise HTTPException(409, "设备正忙")
    result = (transport("/command", {"action":"operator_recover",**recovery}) if usb
              else transport("/operator-recover", recovery))
    if (result.get("ok") is not True or result.get("result") != "completed"
            or result.get("poseVerified") is not True or (verify and result.get("readOnly") is not True)):
        if verify:
            raise HTTPException(409, "只读复查未通过，未移动。请检查站姿和双臂")
        raise HTTPException(409, "机身未确认恢复，请检查姿态，勿连续重试")
    first = transport("/classroom-pose")
    time.sleep(.5)
    second = transport("/classroom-pose")
    if (not all(x.get("recovered") is True and supports_ok(x) and not x.get("cachedAngles") for x in (first,second))
            or any(abs(first["angles"][j]-second["angles"][j])>2 for j in JOINTS)):
        raise HTTPException(409, "恢复后姿势未确认，未执行手势")
    return dict(state="recovered",armMode=arm_profile(second)[0],okReady=True,
                fullReady=accent_ready(first) and accent_ready(second),readOnly=verify)


def classroom_face(prompt, event):
    """Pick a single expression for the student's current learning event."""
    if event in {"mistake", "retry", "draft"}:
        return None
    if prompt == "finish":
        return "heart"
    if prompt == "pass_revise":
        return "proofread"
    if prompt == "pass_solo" and event == "breakthrough":
        return "surprise"
    if prompt == "pass_ready" and event in {"revised", "breakthrough"}:
        return "determined"
    if prompt in {"pass_story", "pass_example"} and event == "first":
        return "expectant"
    if prompt in {"offer", "pass_guide"}:
        return "listening_blink"
    return None


def movement_response(prompt, event, pose, profile, transport):
    """Plan one response before dispatch. Never retry an uncertain movement."""
    base = teaching_response(prompt, event)
    if not profile or event == "chest" or pose.get("armProfile") != "wide-v3":
        return base
    if pose.get("boundedPraise"):
        # Select only measured responses for this bridge before dispatch.
        # Never compensate for a failed command by issuing another motion.
        face = base[-1]
        # Reserve combinations for milestones with verified, neutral arms.
        neutral = profile == "shoulder" and supports_ok(pose)
        if pose.get("lessonHeadV1"):
            if neutral and event == "mistake" and prompt in {"people", "topic", "scope", "length"}:
                return ["shake", "reader_glasses"]
            if event == "retry" or prompt in {"logic", "contrast", "reason", "more_detail"}:
                return ["listen_tilt", "reflect" if event == "retry" else "curious"]
            if prompt in {"pass_fixed", "pass_guide", "pass_draft"} and event != "guided":
                return ["soft_nod", "smile"]
        if neutral and prompt == "pass_point" and event == "first":
            # Having distinguished evidence from reasoning, invite the first claim.
            return ["arm_invite", "clever", "nod"]
        if neutral and prompt == "pass_ready" and event in {"revised", "breakthrough"}:
            return ["nod", "energized", "arm_praise"]
        if neutral and prompt == "pass_ending" and event == "first":
            return ["arm_praise", "grin"]
        if neutral and event == "mistake" and prompt in {"tag_again","label_fix"}:
            return ["tilt", "reader_glasses", "arm_invite"]
        if prompt == "look_away":
            return ["tilt", "curious"]
        if prompt == "posture_tilt":
            return ["arm_invite" if profile == "shoulder" else "tilt", "blink"]
        if neutral and prompt == "pass_explain" and event == "first":
            return ["nod", "curious", "arm_invite"]
        if neutral and prompt == "pass_solo" and event == "breakthrough":
            return ["arm_praise", "energized", "nod"]
        if neutral and prompt == "pass_revise" and event == "first":
            return ["nod", "reader_glasses", "arm_invite"]
        if prompt == "offer":
            return ["tilt", "curious"]
        if event == "retry":
            return ["tilt", "reflect"]
        if prompt == "start":
            return ["short_wave" if profile == "sdk" else "arm_hello", face]
        if prompt == "finish":
            return ["nod","grin","arm_hello"] if profile=="shoulder" and supports_ok(pose) else ["nod","grin"]
        if prompt == "pass_draft" and event == "guided" and profile=="shoulder" and supports_ok(pose):
            return ["nod","reflect","tilt"]
        if prompt == "pass_identify" and event == "first" and profile=="shoulder" and supports_ok(pose):
            return ["arm_praise","cool","nod"]
        if prompt == "pass_example" and event in {"first","guided"}:
            return ["arm_invite" if profile=="shoulder" else "tilt","reflect"]
        if base[0] in {"arm_praise","thumbs_up"}:
            return ["arm_praise" if profile=="shoulder" else "nod",face]
        if base[0] in {"raise_hand","arm_invite"}:
            return ["arm_invite" if profile=="shoulder" else "tilt",face]
        if base[0]=="short_wave":
            return ["tilt",face]
        return base
    sequence = COMBINATIONS.get((prompt,event))
    if sequence and supports_ok(pose):
        try:
            caps = transport("/capabilities")
            available = {a.get("id") for a in caps.get("actions", []) if a.get("unsafe") is False}
            if all(SDK_GESTURES[move] in available for move in sequence[::2]):
                return list(sequence)
            # Shorten before dispatch only. Do not substitute an unsafe clip.
            return [move for move in sequence[:1] if SDK_GESTURES[move] in available] + [sequence[1]]
        except (HTTPException, OSError, ValueError, http.client.HTTPException):
            return [sequence[1]]
    # Keys refer to the next writing task. Keep four correct answers as a nod.
    choice = None
    if prompt == "finish":
        choice = ("goodbye", "grin")
    elif prompt == "pass_solo" and event == "breakthrough":
        choice = ("wow", "energized")
    elif prompt == "pass_example" and event in {"first", "guided"}:
        choice = ("invite_example", "reflect")
    elif (prompt == "pass_ready" and event in {"first", "revised"}) or (
            prompt == "pass_ending" and event == "first"):
        # Never dispatch the stock clip directly. Older bridges cannot restore both arms.
        if supports_ok(pose):
            return ["ok_sign", "clever", "nod"] if prompt == "pass_ready" else ["ok_sign", "grin"]
        return ["nod", "clever"]
    if choice:
        try:
            caps = transport("/capabilities")
            if any(a.get("id") == LESSON_GESTURES[choice[0]] and a.get("unsafe") is False
                   for a in caps.get("actions", [])):
                if pose.get("officialOkV6") is True or pose.get("shoulderOkV3") is True:
                    if choice[0] == "wow":
                        return [*choice, "nod"]
                    if choice[0] == "invite_example" and event == "guided":
                        return [*choice, "tilt"]
                return list(choice)
        except (HTTPException, OSError, ValueError, http.client.HTTPException):
            # An unknown device state must not trigger an alternative movement.
            return [base[-1]]
    return base


def lesson_pose(transport):
    """Wait briefly for an in-flight return. Never clear a lock or repeat a command."""
    pose = transport("/classroom-pose")
    for _ in range(3):
        if not (pose.get("busy") and pose.get("cachedAngles")
                and pose.get("okPhase") in {"shoulderReturn", "recovering", "waveHome"}
                and pose.get("posture") == "STAND"):
            break
        time.sleep(.2)
        pose = transport("/classroom-pose")
    return pose


def narration_pose(initial, profile, transport):
    """Recheck a transient sample only within the verified neutral envelope."""
    current = transport("/classroom-pose")
    kind, reason = arm_profile(current)
    changed = "语音准备期间站姿变化，本次暂停动作"
    if kind != profile or current.get("cachedAngles"):
        return initial, reason or changed
    def close(a,b):
        return all(abs(a["angles"][j] - b["angles"][j]) <= 2 for j in JOINTS)
    if close(initial,current):
        return current, ""
    # Both samples must be valid home poses. No retry of a motor command.
    if not (accent_ready(initial) and accent_ready(current)):
        return initial, changed
    for _ in range(2):
        time.sleep(.2)
        check = transport("/classroom-pose")
        if not accent_ready(check) or not close(current,check):
            return initial, changed
        current = check
    return current, ""


def stable_profile(pose, transport):
    profile, issue = arm_profile(pose)
    if profile != "sdk":
        return profile, issue
    if pose.get("bodyResetV2"):
        return None, "当前为原厂复位姿势，请由老师点「恢复手势」核对课堂站姿"
    time.sleep(.35)
    second = transport("/classroom-pose")
    profile, issue = arm_profile(second)
    if profile != "sdk" or any(abs(second["angles"][k] - pose["angles"][k]) > 2 for k in JOINTS):
        return None, issue or "站姿尚未稳定，动作已暂停"
    return profile, ""


def verified_sdk_arm(transport, body, before):
    """A completion callback alone cannot confirm an arm actually lifted."""
    travel = 0
    unsafe_sample = False
    with ThreadPoolExecutor(max_workers=1) as pool:
        command = pool.submit(transport, "/command", body)
        while not command.done():
            concurrent.futures.wait([command], timeout=.35)
            if command.done():
                break
            sample = transport("/classroom-pose")
            internal_lock = body.get("gesture") == "ok_home" and sample.get("busy") is True
            if (sample.get("blocked") and not internal_lock) or sample.get("posture") != "STAND":
                unsafe_sample = True
                break
            travel = max(travel, *(abs(sample["angles"][k] - before[k]) for k in RESET_ARMS))
        result = command.result()
    if result.get("ok") is not True or result.get("result") != "completed":
        if body.get("gesture") == "ok_home":
            phase = {"raiseRight":"右肩抬起","raiseLeft":"左肩抬起","lowerLeft":"左肩收回","lowerRight":"右肩收回",
                     "preflight":"起始检查", "raise":"抬臂", "peak":"手势确认",
                     "lower":"收手", "home":"回位确认"}.get(result.get("phase"),"动作检查")
            why = {"unstable pose":"关节读数尚未稳定","gesture not confirmed":"抬臂幅度未确认",
                   "return mismatch":"回位偏差超出范围","not standing":"站姿变化",
                   "recovery not confirmed":"未收到官方复位回执","move not confirmed":"未收到关节回执","action busy":"动作资源忙",
                   "arm unavailable":"手臂忙或保护已锁定","check standing pose":"站姿未通过检查",
                   "missing angle":"关节读数不完整","angle read failed":"关节读取失败"}
            raise HTTPException(409, f"OK {phase}失败 · {why.get(result.get('message'), '动作未确认')}，请勿重试")
        raise HTTPException(502, "未收到动作完成回执，请勿重复操作")
    if unsafe_sample:
        raise HTTPException(409, "动作中站姿变化，请检查悟空")
    time.sleep(.65)
    after = transport("/classroom-pose")
    if body.get("gesture") == "ok_home":
        if not supports_ok(after) or after.get("okPhase") != "verified":
            raise HTTPException(409, "OK 收手未确认，请检查悟空")
        result = {**result, "homePose": after}
    elif (body.get("actionId") == "random_short4" and after.get("greetingRestV7") is True
          and after.get("okPhase") == "waveVerified" and after.get("ok") is True
          and after.get("cachedAngles") is False and arm_profile(after)[0] == "shoulder"
          and all(abs(before[k]-v)<=4 for k,v in RESET_ARMS.items())
          and all(abs(after["angles"][k]-(94 if k=="3" else 120))<=2 for k in JOINTS)):
        # The fixed greeting ends with both arms down. No other clip may change its baseline.
        pass
    elif not arm_profile(after)[0] or any(abs(after["angles"][k]-before[k]) > 4 for k in JOINTS):
        raise HTTPException(409, "手势回位未确认，请检查悟空")
    if travel < 15:
        raise HTTPException(409, "未测到明显抬臂，请检查悟空")
    return result


def execute(cue, transport, volume=100, speech=None, *, profile=None):
    # Quarantined after a fall during the return phase. Includes stale clients.
    if cue == "both_cheer":
        raise HTTPException(409, "双臂庆祝已停用，未发送动作")
    if cue in LESSON_GESTURES and profile not in {"sdk", "shoulder"}:
        raise HTTPException(409, "新手势需要先检查站姿")
    if profile == "sdk":
        cue = RESET_ACTIONS.get(cue, cue)
    health = transport("/health")
    if health.get("ok") is not True or health.get("service") != "wukong-agent":
        raise HTTPException(502, "未识别到悟空")
    if cue == "connect":
        return {"state": "connected"}
    if cue == "left_invite" and (profile != "shoulder" or not accent_ready(transport("/classroom-pose"))):
        raise HTTPException(409, "双臂起始位置尚未确认")
    if cue in ACTIONS:
        path = "/command"
        body = dict(action="classroom_arm", gesture=ACTIONS[cue])
    elif cue in SDK_GESTURES:
        caps = transport("/capabilities")
        if not any(x.get("id") == SDK_GESTURES[cue] and x.get("unsafe") is False for x in caps.get("actions", [])):
            if cue in OPTIONAL_MOTION and profile != "sdk":
                return execute(OPTIONAL_MOTION[cue], transport)
            raise HTTPException(409, "设备不支持该反应")
        path = "/command"
        body = dict(action="play_action", expression="none", actionId=SDK_GESTURES[cue])
    elif cue in EXPRESSIONS:
        caps = transport("/capabilities")
        available = {x.get("id") for x in caps.get("expressions", [])}
        if EXPRESSIONS[cue] not in available:
            cue = FACE_BACKUP.get(cue, cue)
        valid = EXPRESSIONS[cue] in available
        body = dict(action="none", expression="play_expression", expressionId=EXPRESSIONS[cue], loopCount=1)
        if not valid:
            raise HTTPException(409, "设备不支持该反应")
        path = "/command"
    else:
        if cue not in lines:
            raise HTTPException(422, "未知示范")
        path = "/play-audio"
        body = speech or (KB_PATH.parents[2] / "frontend/public/social" / (cue + ".wav")).read_bytes()
        body = audio_output.scale(body, volume)
    status = transport("/status")
    if status.get("ok") is not True or status.get("actionPlaying") is not False or status.get("audioPlaying"):
        raise HTTPException(409, "设备正忙")
    if cue == "ok_sign":
        before = transport("/classroom-pose")
        if not profile or arm_profile(before)[0] != profile or not supports_ok(before):
            raise HTTPException(409, "双臂未通过 OK 起始检查")
        result = verified_sdk_arm(transport, body, before["angles"])
    elif cue in SDK_GESTURES and cue not in HEAD and profile:
        before = transport("/classroom-pose")
        if arm_profile(before)[0] != profile:
            raise HTTPException(409, "执行前站姿变化，未抬臂")
        if cue in LESSON_GESTURES and before.get("armProfile") != "wide-v3":
            raise HTTPException(409, "手臂回位检查不可用")
        if before.get("armProfile") == "wide-v3":
            result = verified_sdk_arm(transport, body, before["angles"])
        else:
            result = transport(path, body)
    else:
        result = transport(path, body)
    if result.get("ok") is not True or result.get("result") != "completed":
        if cue in ACTIONS:
            reason = {
                "unstable pose": "站姿仍在变化，未抬手",
                "check standing pose": "腰部、腿部或右臂位置未通过机身检查，未抬手",
                "not standing": "悟空未站立，未抬手",
                "return mismatch": "动作后关节位置偏离，已暂停手势",
                "gesture not confirmed": "抬臂幅度未确认，已暂停手势",
                "move not confirmed": "未收到关节回执，已暂停手势",
            }.get(result.get("message"))
            if reason:
                raise HTTPException(409, reason)
        raise HTTPException(502, "设备未确认完成")
    if cue in ACTIONS and (result.get("poseVerified") is not True or result.get("gesture") != ACTIONS[cue]):
        raise HTTPException(502, "手臂回位未确认")
    if cue == "ok_sign" and result.get("homePose"):
        return {"state":"completed","performed":cue,"homePose":result["homePose"]}
    return {"state": "completed", "performed": cue}


@router.post("/reader-key")
def reader_key(request: Request):
    writing_vision.check_client(request)
    try:
        port = usb_robot.selected()
        data = usb_robot.exchange(port, "/reader-key", None) if port else exchange("/reader-key")
        if (data.get("ok") is True and isinstance(data.get("session"), str)
                and type(data.get("press")) is int and type(data.get("ageMs")) is int):
            return {k: data[k] for k in ("session", "press", "ageMs")}
    except (HTTPException, OSError, ValueError, KeyError, http.client.HTTPException):
        pass
    raise HTTPException(503, "胸键暂不可用，请检查机身桥接版本")


@router.get("/battery")
def battery_status(request: Request):
    if request.headers.get("origin") not in (None, *writing_vision.allowed) or request.headers.get("x-classroom") != "social":
        raise HTTPException(403)
    if usb_robot.paired_serial():
        return {"battery": usb_robot.battery()}
    try:
        value = exchange("/battery")
        if type(value.get("percent")) is int and 0 <= value["percent"] <= 100 and type(value.get("charging")) is bool:
            return {"battery": {"percent": value["percent"], "charging": value["charging"]}}
    except (HTTPException, OSError, ValueError, KeyError, http.client.HTTPException):
        pass
    return {"battery": None}


@router.get("/output")
def audio_status(request: Request):
    if request.headers.get("origin") not in (None,"http://localhost:5173","http://127.0.0.1:5173","http://127.0.0.1:8000"):
        raise HTTPException(403)
    device=audio_output.output()
    return {"name":device["name"] if device else None}


class TeacherSpeech(BaseModel):
    onlineVoice: bool = False
    text: str = Field(min_length=1, max_length=160)


# Only the current opening dialog can authorize one stand on this transport.
# Access is serialized by the same device lock as motion commands.
pending_help: tuple[str,float,int|None] | None = None
pending_stand: tuple[str, float, int | None] | None = None


@router.post("/robot/{cue}")
def robot(cue: str, request: Request, speech: TeacherSpeech | None = None, volume:int=Query(100,ge=0,le=100),
          output:Literal["robot","bluetooth"]="robot", standalone:bool=False):
    global pending_stand, pending_help
    origin = request.headers.get("origin")
    if origin and origin not in ("http://127.0.0.1:5173", "http://localhost:5173", "http://127.0.0.1:8000"):
        raise HTTPException(403)
    if request.headers.get("x-classroom") != "social":
        raise HTTPException(403)
    if not lock.acquire(False):
        raise HTTPException(409, "设备正忙")
    pool = None
    try:
        if standalone and (cue not in lines or output!="bluetooth"):
            raise HTTPException(422,"独立播放仅支持蓝牙语音")
        port = None if standalone else usb_robot.selected()
        if cue != "connect":
            pending_help = None
        headset = audio_output.output() if output=="bluetooth" and volume and cue!="connect" and cue not in MOTIONS and cue not in EXPRESSIONS else None

        motion_paused = os.getenv("WUKONG_PAUSE_MOTION") == "1"

        face_dispatch = threading.Event()
        audio_dispatch = threading.Event()
        timing_ready = threading.Event()
        tilt_at = 0.0

        def mark_offer_start(data):
            nonlocal tilt_at
            with wave.open(io.BytesIO(data), "rb") as audio:
                duration = audio.getnframes() / audio.getframerate()
            # SDK 038 lasts 3 seconds. Reserve the final fraction for returning
            # upright, allowing for pose, capability and idle checks before start.
            tilt_at = time.monotonic() + max(0.0, duration - 2.85)
            timing_ready.set()

        def transport(path, body=None):
            if path == "/command" and body.get("expression") == "play_expression":
                face_dispatch.set()
            if path == "/play-audio":
                audio_dispatch.set()
            if cue == "teach-offer" and path == "/play-audio":
                mark_offer_start(body)
            if motion_paused and path == "/command" and body.get("action") != "none":
                raise HTTPException(409, "关节动作已暂停")
            return usb_robot.exchange(port, path, body) if port else exchange(path, body)

        if cue == "recover-gestures":
            if standalone or motion_paused or request.headers.get("x-recovery-confirm") != "clear-floor":
                raise HTTPException(409, "请先确认悟空周围安全")
            return recover_gestures(transport, bool(port))
        pose_issue = ""
        opening = cue == "teach-start" and not standalone
        decision = request.headers.get("x-opening-choice")
        if decision and not opening:
            raise HTTPException(400, "只能在开课时确认起立")
        if opening:
            pending, pending_stand = pending_stand, None
            if decision:
                if (not pending or pending[1] < time.monotonic() or pending[2] != port
                        or pending[0] != request.headers.get("x-opening-token")
                        or decision not in {"stand", "skip"}):
                    raise HTTPException(409, "确认已失效，请重新开课")
                if decision == "skip":
                    motion_paused = True
                    pose_issue = "本次坐姿开课"
        event = request.headers.get("x-writing-feedback", "")
        transition = TRANSITIONS.get(cue)
        def play(prompt):
            if volume==0:
                return "muted"
            if output=="bluetooth" and not headset:
                return "unavailable"
            dynamic = None
            if speech and speech.onlineVoice:
                if transition and speech.text != lines[prompt]:
                    dynamic = audio_output.teacher_voice(speech.text, timeout=2.0)
                elif not transition:
                    dynamic = audio_output.teacher_voice(speech.text)
            if output=="bluetooth":
                data=dynamic or (KB_PATH.parents[2]/"frontend/public/social"/(prompt+".wav")).read_bytes()
                try:
                    if cue == "teach-offer":
                        mark_offer_start(data)
                    audio_dispatch.set()
                    audio_output.bluetooth(data,volume,headset["uid"])
                except HTTPException:
                    return "unavailable"
                return "headphones"
            execute(prompt,transport,volume,dynamic)
            return prompt

        def stand_failure(reason):
            # A missing receipt must never trigger another device command.
            finished = [play("start")] if output == "bluetooth" or volume == 0 else []
            return {"state": "stand_failed", "poseIssue": reason, "finished": finished,
                    "motionPaused": True}

        # Bluetooth is independent of the robot. Start it before even reading pose.
        # The current bridge serves WAV and motion on separate worker threads.
        narration = None
        spoken = None
        if cue == "teach-offer" and volume and (output == "robot" or headset):
            # Schedule the one-shot SDK tilt against the actual WAV, without
            # freezing a joint or replaying the gesture after an uncertain reply.
            pool = ThreadPoolExecutor(max_workers=2)
            narration = pool.submit(play, "offer")
            narration.add_done_callback(lambda _: timing_ready.set())
            timing_ready.wait()
            if not tilt_at:
                narration.result()
            else:
                concurrent.futures.wait([narration], timeout=max(0, tilt_at - time.monotonic()))
        elif transition and volume and output == "bluetooth":
            pool = ThreadPoolExecutor(max_workers=2)
            narration = pool.submit(play, transition)
        pose = {}
        profile = None
        if not standalone and not motion_paused and (cue == "connect" or cue in MOTIONS or cue.startswith(("teach-", "corrected-")) or cue == "reading-passed"):
            try:
                pose = lesson_pose(transport)
                if (opening and pose.get("posture") in {"SQUATDOWN", "KNEELING", "SITDOWN"}
                        and not pose.get("busy") and not pose.get("blocked")):
                    if not decision:
                        token = secrets.token_urlsafe(24)
                        pending_stand = (token, time.monotonic() + 120, port)
                        return {"state": "confirm_stand", "openingToken": token}
                    status = transport("/status")
                    if status.get("ok") is not True or status.get("actionPlaying") is not False or status.get("audioPlaying"):
                        return stand_failure("悟空正忙")
                    # The bridge independently checks posture. No retry after a lost receipt.
                    result = (transport("/command", {"action": "operator_stand"}) if port else
                              transport("/operator-stand", {"confirm": "clear-floor"}))
                    if result.get("ok") is not True or result.get("result") != "completed":
                        return stand_failure("起立未确认，请检查悟空姿态")
                    pose = transport("/classroom-pose")
                profile, pose_issue = stable_profile(pose, transport)
            except (HTTPException, OSError, ValueError, TypeError, KeyError, http.client.HTTPException):
                pose_issue = "未获取到站姿"
                if decision == "stand":
                    return stand_failure(pose_issue)
            if decision == "stand" and (pose.get("posture") != "STAND" or pose.get("busy") or pose.get("blocked")):
                return stand_failure(pose_issue)
            motion_paused = bool(pose_issue)

        if motion_paused and cue in MOTIONS:
            return {"state": "skipped", "finished": [], "motionPaused": True, "poseIssue": pose_issue}
        if cue == "arm_hello":
            result = execute(cue, transport, profile=profile)
            return {**result, "finished": [result["performed"]]}
        if cue in HEAD or cue in {"thinking", "smile"}:
            execute(cue, transport)
            return {"state": "completed", "finished": [cue]}
        if cue in lines:
            return {"state":"completed","finished":[play(cue)]}
        if cue == "reading-passed" or cue.startswith(("teach-","corrected-")):
            correction=cue.startswith("corrected-")
            prompt = "pass_story" if cue == "reading-passed" else cue.split("-",1)[1]
            if correction and prompt not in {"returning","return_ok","contrast"}:
                raise HTTPException(422, "不是可确认的回答")
            if prompt not in lines:
                raise HTTPException(422, "未知教学事件")
            # Wait for any required stand confirmation, never for the gesture.
            # Offers and transitions have already scheduled their own narration.
            if volume and narration is None and spoken is None:
                if output == "bluetooth" or pose.get("boundedPraise"):
                    pool = ThreadPoolExecutor(max_workers=2)
                    narration = pool.submit(play, prompt)
                elif transition or (opening and not motion_paused):
                    spoken = play(prompt)
            if narration is not None and pose.get("boundedPraise") and cue != "teach-offer":
                # Wait for synthesis and audio dispatch, not WAV completion.
                narration.add_done_callback(lambda _: audio_dispatch.set())
                audio_dispatch.wait()
                if narration.done():
                    narration.result()
                # A slow synth can outlive the original stance sample.
                if profile and not motion_paused:
                    pose, pose_issue = narration_pose(pose, profile, transport)
                    motion_paused = bool(pose_issue)
            response = ["nod", "smile"] if correction else lesson_response(prompt, event, pose, profile, transport)
            if profile == "sdk":
                response = [RESET_ACTIONS.get(item,item) for item in response]
            planned = [x for x in response if x in MOTIONS]
            # Do not wait several seconds for expression completion between
            # movements. Keep both pose checks before the second gesture.
            if pose.get("lessonHeadV1") and len(planned) == 2:
                response = [*planned, response[1]]
            # The bridge uses distinct MediaPlayer, ExpressApi and motor workers.
            # Let the face begin with the sentence. Never overlap two movements.
            face_job = None
            if pose.get("lessonArmsV2") and narration is not None and planned and not motion_paused:
                face_name = next((x for x in response if x in EXPRESSIONS), None)
                if face_name and pool is not None:
                    face_job = pool.submit(execute,face_name,transport,profile=profile)
                    face_job.add_done_callback(lambda _:face_dispatch.set())
                    face_dispatch.wait()
            actions = [*response, prompt]
            finished = []
            device_error = False
            arm_error = False
            arm_issue = ""
            head_error = False
            for action in actions:
                if action != prompt and (device_error or ((motion_paused or arm_error or head_error) and action in MOTIONS)):
                    continue
                try:
                    if action==prompt:
                        if narration is not None:
                            finished.append(narration.result())
                        else:
                            finished.append(spoken or play(prompt))
                        continue
                    try:
                        if action in MOTIONS and any(x in MOTIONS for x in finished):
                            # Never queue the second movement on the device. Recheck after the first receipt.
                            for _ in range(2):
                                time.sleep(.25)
                                current = transport("/classroom-pose")
                                if (arm_profile(current)[0] != profile or
                                        any(abs(current["angles"][k]-pose["angles"][k]) > 4 for k in JOINTS)):
                                    raise HTTPException(409, "前一个动作未回位，已停止组合")
                        if face_job is not None and action in EXPRESSIONS:
                            receipt = face_job.result()
                        else:
                            receipt = execute(action, transport, profile=profile)
                        action = receipt["performed"]
                        if action == "ok_sign" and "homePose" in receipt:
                            pose = receipt["homePose"]
                            profile = arm_profile(pose)[0]
                    except HTTPException as exc:
                        if (exc.detail == "设备不支持该反应"
                                and action in EXPRESSIONS and action != "smile"):
                            action = "smile"
                            execute(action, transport)
                        else:
                            raise
                except (HTTPException, OSError, ValueError, KeyError, http.client.HTTPException) as exc:
                    if action in HEAD:
                        head_error = True
                        continue
                    if action in MOTIONS:
                        # Never retry a movement after an ambiguous receipt.
                        arm_error = True
                        if isinstance(exc, HTTPException):
                            arm_issue = exc.detail
                        continue
                    # The robot may finish a wave before its long WAV loses
                    # the connection. Keep independent receipts and never resend.
                    if action == prompt and narration is not None and finished:
                        device_error = True
                        continue
                    if action in EXPRESSIONS and narration is not None and pose.get("boundedPraise"):
                        device_error = True
                        continue
                    if action == prompt or (output != "bluetooth" and not opening):
                        if isinstance(exc, HTTPException) and exc.detail == "设备不支持该反应" and action != prompt:
                            continue
                        raise
                    if isinstance(exc, HTTPException) and exc.detail == "设备不支持该反应":
                        continue
                    # Bluetooth runs on the Mac. Never repeat a possibly completed movement.
                    device_error = True
                    continue
                finished.append(action)
            if arm_error:
                # Read only. A negative receipt can leave the device interlock set.
                try:
                    final_pose = transport("/classroom-pose")
                    if final_pose.get("busy") and final_pose.get("cachedAngles"):
                        motion_paused = True
                        pose_issue = arm_profile(final_pose)[1]
                    elif final_pose.get("blocked"):
                        motion_paused = True
                        pose_issue = (arm_issue or "手势未完成") + " · 关节保护已锁定"
                except (HTTPException, OSError, ValueError, KeyError, http.client.HTTPException):
                    motion_paused = True
                    pose_issue = arm_issue or "动作后站姿未确认"
            # Count receipts, never requested cues. A muted or unavailable speaker
            # must not look like a confirmed voice, even when both other cues ran.
            channels = {
                "motion": next((x for x in finished if x in MOTIONS), None),
                "face": next((x for x in finished if x in EXPRESSIONS), None),
                "voice": next((x for x in finished if x in {"headphones", prompt}), None),
            }
            motions = [x for x in finished if x in MOTIONS]
            reply = {}
            if cue == "teach-offer" and channels["voice"] and not device_error and not standalone:
                ticket = secrets.token_hex(16)
                pending_help = (ticket, time.monotonic()+8, port)
                reply["helpTicket"] = ticket
            complete = all(channels.values()) and len(motions) == len(planned)
            return {**reply, "state": "completed" if complete else "partial", "channels": channels, "motions": motions, "plannedMotions": planned,
                    "finished": finished, "armError": arm_error, "armIssue": arm_issue, "headError": head_error,
                    "motionPaused": motion_paused, "poseIssue": pose_issue, "deviceError": device_error}
        return {**execute(cue, transport, profile=profile), "armMode":profile, "motionPaused": motion_paused, "poseIssue": pose_issue, "transport": "USB" if port else "Wi-Fi"}
    except FileNotFoundError:
        raise HTTPException(503, "未找到配对文件")
    except (OSError, ValueError, KeyError, http.client.HTTPException):
        raise HTTPException(503, "请检查配对与无线连接")
    finally:
        if pool is not None:
            pool.shutdown(wait=True)
        lock.release()


@router.post("/help-voice")
def help_voice_reply(request: Request):
    global pending_help
    writing_vision.check_client(request)
    if not lock.acquire(False):
        raise HTTPException(409, "悟空正在忙")
    try:
        ticket = request.headers.get("x-help-ticket", "")
        if not pending_help or not secrets.compare_digest(ticket, pending_help[0]) or time.monotonic()>pending_help[1]:
            raise HTTPException(409, "询问已结束")
        port = pending_help[2]
        pending_help = None
        if port != usb_robot.selected():
            raise HTTPException(409, "悟空连接已切换")
        data = (usb_robot.exchange(port,"/help-answer",{"intent":"help"}) if port
                else exchange("/help-answer",{"intent":"help"}))
        value = data.get("choice")
        return {"choice": value if value in ("yes","no") else "unknown"}
    except (OSError,ValueError,http.client.HTTPException):
        raise HTTPException(503,"悟空暂时听不清") from None
    finally:
        lock.release()
