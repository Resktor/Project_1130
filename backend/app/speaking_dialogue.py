"""Welcome desk teaching policy. Only receipts commit a robot utterance."""

from uuid import uuid4

from . import speaking_cues
from .kb_service import load_kb
from .speaking_language import understand

UNIT = "unit-speaking-welcome"
KB = load_kb(UNIT)
ROUTES = KB["routes"]
NAMES = KB["nodes"]
OPTIONS = [k for k, r in ROUTES.items() if not (KB["avoidStairs"] and r["stairs"])]
FAST = min(OPTIONS, key=lambda k: ROUTES[k]["seconds"])
FAR = max(OPTIONS, key=lambda k: ROUTES[k]["meters"])
EXPECTED = {"plaza": True, "faster": FAST, "farther": FAR}
for field, gap in [("meters", "distanceGap"), ("seconds", "timeGap")]:
    values = [ROUTES[k][field] for k in OPTIONS]
    EXPECTED[gap] = max(values) - min(values)
for key, route in ROUTES.items():
    for field in ["stairs", "meters", "seconds", "side"]:
        EXPECTED[f"{key}.{field}"] = route[field]

LABELS = {
    "reference": "建议指的是哪条路",
    "stairs": "建议与通行限制冲突",
    "plaza": "从正门到广场的走法",
    "access": "三条路线的通行条件",
    "distance": "两条可行路线的距离取舍",
    "time": "两条可行路线的时间差和方向",
    "distanceGap": "两线相差的距离",
    "verify": "与地图不符的说法",
    "repair": "重新核对走法",
    "repeat": "转写不确定",
}
SERVICES = {
    "align": ["S1", "S4", "S5"],
    "role_open": ["S2", "S3", "S4"],
    "explain": ["S2", "S3", "S4", "S5"],
    "clarify": ["S2", "S3", "S4", "S5"],
    "decide_retell": ["S2", "S4", "S5"],
    "done": ["S1", "S5"],
}


def new_session(student, scenario, history, source="simulated"):
    recent = history[0] if history else None
    last = recent["learningEvidence"] if recent else {}
    assisted = last.get("time_comparison", {}).get("performance") == "assisted"
    advanced = last.get("route_explanation", {}).get("performance") == "independent"
    chosen = scenario or ("B" if advanced and recent["scenarioId"] == "A" else "A")
    plan = (
        ["无历史，使用基线难度"]
        if not recent
        else [f"最近一次{'模拟' if source == 'simulated' else '正式'}任务 {recent['scenarioId']}"]
    )
    if advanced:
        plan.append("路线说明已独立完成，增加精确距离比较")
    if assisted:
        plan.append("上次比较受助，先独立尝试，再按需求助")
    if recent and recent["hadReference"]:
        plan.append("上次出现指代澄清，本轮邀请指图说明")
    plan.append("保留听者独立回述和核验")
    s = {
        "sessionId": "spk_" + uuid4().hex,
        "studentId": student,
        "unitId": UNIT,
        "source": source,
        "scenarioId": chosen,
        "scenario": KB["scenarios"][chosen],
        "plan": plan,
        "advanced": advanced,
        "invitePoint": bool(recent and recent["hadReference"]),
        "independentFirst": assisted,
        "sessionVersion": 0,
        "phase": "align",
        "floorOwner": "student",
        "robotBusySpeaking": False,
        "activePointing": None,
        "expressedFacts": {},
        "factHistory": [],
        "pendingClarification": None,
        "asked": None,
        "recommendedRoute": None,
        "chosenRoute": None,
        "confirmedRoute": None,
        "candidate": None,
        "hadReference": False,
        "unresolved": False,
        "lastSubject": None,
        "issues": [],
        "attempts": {},
        "scaffoldExposure": 0,
        "scaffoldUsage": 0,
        "hint": None,
        "needsShown": 0,
        "retellIndex": 0,
        "corrected": False,
        "shared": False,
        "dialogue": [],
        "trace": [],
        "speechIds": [],
        "blocked": [],
        "currentDirective": None,
        "nextPractice": "听取走法并核验",
        "rounds": 0,
        "observation": "",
        "engine": "pending",
        "completed": False,
        "waitingRepair": False,
        "speaking": False,
        "learningEvidence": {
            k: {"source": source, "performance": "unsampled", "quotes": []} for k in KB["evidence"]
        },
    }
    emit(s, "standby_ack", "T01", "；".join(plan), wait=["ready"])
    s["issues"] = [LABELS[k] for k in gaps(s)]
    return s


def gaps(s):
    if "workshop" in s:
        return []
    facts = s["expressedFacts"]
    missing = []
    if s["unresolved"]:
        missing.append("reference")
    if s["recommendedRoute"] and s["recommendedRoute"] not in OPTIONS:
        missing.append("stairs")
    if any(not f["correct"] for f in facts.values()):
        missing.append("verify")
    if "plaza" not in facts:
        missing.append("plaza")
    if any(f"{k}.stairs" not in facts for k in ROUTES):
        missing.append("access")
    need_time = not {"faster", "timeGap"} <= facts.keys()
    need_distance = "farther" not in facts and not all(f"{k}.meters" in facts for k in OPTIONS)
    if need_time and s["scenario"]["preference"] == "seconds":
        missing.append("time")
    if need_distance:
        missing.append("distance")
    if need_time and "time" not in missing:
        missing.append("time")
    if (
        s["advanced"]
        and not need_distance
        and "distanceGap" not in facts
        and not all(f"{k}.meters" in facts for k in OPTIONS)
    ):
        missing.append("distanceGap")
    return missing


def emit(s, intent, step, reason, line=None, focus=None, wait=None, *, target=None, speech_rate=1.0):
    old = s["currentDirective"]
    if old and old["status"] in ("generated", "sent", "running"):
        old["status"] = "cancelled"
    modes = {"T01": ["M4", "M6"], "T09": ["M6"]}.get(step, ["M1", "M2", "M3"])
    phase = s["phase"]
    d = {
        "directiveId": "dir_" + uuid4().hex,
        "sessionId": s["sessionId"],
        "role": KB["role"],
        "phase": phase,
        "stepCode": step,
        "mechanisms": modes,
        "services": SERVICES[phase],
        "intent": intent,
        "attentionTarget": target or ("pad" if focus else "student"),
        "mapFocus": focus,
        "allowSpeech": bool(line),
        "utteranceEn": line,
        "speechRate": speech_rate,
        "reason": reason,
        "expectedNext": wait or (["playback_completed"] if line else ["student_continues"]),
        "status": "generated",
        "facts": {k: f["value"] for k, f in s["expressedFacts"].items()},
        "missing": [LABELS[k] for k in gaps(s)],
        "pad": {
            "needs": s["needsShown"],
            "hint": s["hint"],
            "segment": s["retellIndex"],
            "chosen": s["chosenRoute"],
            "confirmed": s["confirmedRoute"],
        },
    }
    d["clarification"] = s["pendingClarification"]
    d["gesture"] = speaking_cues.gesture(d)
    d["expression"] = speaking_cues.expression(d)
    s["trace"].append(d)
    s.update(currentDirective=d, floorOwner="robot" if line else "student", robotBusySpeaking=False)


def sample(s, name, raw, assisted=False):
    entry = s["learningEvidence"][name]
    entry["quotes"].append(raw)
    entry["performance"] = "assisted" if assisted else "independent"


def record(s, meaning, text, speech_id):
    claims = {}
    if meaning.plaza:
        claims["plaza"] = True
    for attr in ("stairs", "seconds", "meters", "sides"):
        for route, value in getattr(meaning, attr).items():
            claims[f"{route}.{'side' if attr == 'sides' else attr}"] = value
    for key in ("timeGap", "distanceGap", "faster", "farther"):
        value = getattr(meaning, key)
        if value is not None:
            claims[key] = value
    for key, value in claims.items():
        prev = s["expressedFacts"].get(key)
        fact = {
            "key": key,
            "value": value,
            "correct": value == EXPECTED[key],
            "quote": text,
            "source": s["source"],
            "speechId": speech_id,
            "revision": bool(prev and prev["value"] != value),
        }
        s["factHistory"].append(fact)
        s["expressedFacts"][key] = fact
        if fact["revision"]:
            s["corrected"] = True
    if meaning.named:
        s["lastSubject"] = meaning.named[0] if "than" in text.lower() else meaning.named[-1]
    if any(k == "plaza" or "." in k for k in claims):
        sample(s, "route_explanation", text)
    if "timeGap" in claims and s["scaffoldExposure"] and "quicker than" in text.lower():
        s["scaffoldUsage"] += 1
    if (
        {"faster", "timeGap"} <= s["expressedFacts"].keys()
        and ("timeGap" in claims or "faster" in claims)
        and all(s["expressedFacts"][k]["correct"] for k in ("faster", "timeGap"))
    ):
        sample(s, "time_comparison", text, bool(s["scaffoldExposure"]))
    return claims


def question(s, key, focus):
    if key == "reference":
        if focus:
            return f"Via {NAMES[focus]}? Which way do I go at the plaza?"
        return "Which route do you mean? Could you name it?"
    if key == "verify":
        wrong = next(k for k, v in s["expressedFacts"].items() if not v["correct"])
        if wrong in ("faster", "timeGap") or wrong.endswith(".seconds"):
            return "Could you check the times again? Which is quicker, and by how much?"
        if wrong.endswith((".side", ".stairs")):
            return f"Could you check the path and steps at {NAMES[wrong[0]]} again?"
        return "Could you check the walking distances again?"
    if key == "access":
        missing = [NAMES[k] for k in ROUTES if f"{k}.stairs" not in s["expressedFacts"]]
        return "What about stairs on the way via " + " or ".join(missing) + "?"
    return {
        "stairs": "I can't manage stairs. Is there another route you would recommend?",
        "plaza": "Which way do I go from the Main Gate before the paths split?",
        "distance": (
            "How much extra walking would the quicker path involve?"
            if s["scenario"]["preference"] == "seconds"
            else "Which step-free path would mean less walking?"
        ),
        "distanceGap": "How much farther would I have to walk?",
        "time": s["scenario"]["question"]
        + (" Could you explain it in your own words?" if s["independentFirst"] else ""),
        "repair": "Sorry, which part should I change?",
        "repeat": "Sorry, could you say that again?",
    }[key]


def clarify(s, key, ask=False):
    focus = s["candidate"] if key == "reference" else None
    s.update(phase="clarify", pendingClarification=key)
    reason = LABELS[key]
    if s["attempts"].get(key, 0) >= 2:
        emit(s, "listen_and_react", "T08", reason + "，已核对两次，等学生自行补充", focus=focus)
    elif ask:
        emit(s, "ask_clarification", "T08", reason, question(s, key, focus), focus)
    else:
        emit(
            s,
            "request_turn",
            "T08",
            reason + "，先举手等待让轮",
            focus=focus,
            wait=["student_yields_turn", "student_continues"],
            target="student",
        )


def retell(s):
    route = s["chosenRoute"]
    i = s["retellIndex"]
    path = ROUTES[route]["path"]
    lines = [
        s["scenario"]["decision"],
        f"From the {NAMES[path[0]]}, I'll go straight to {NAMES[path[1]]}.",
        f"Then I'll take the {ROUTES[route]['side']} path via {NAMES[path[2]]}.",
        f"That takes me to the {NAMES[path[3]]}, right?",
    ]
    emit(
        s,
        "decide_and_retell",
        "T07" if i == 0 else "T10",
        "按新生偏好选择可通行路线" if not i else "逐段回述，等待核验",
        lines[i],
        path[i] if i else route,
        target="student" if i == 3 else "pad",
    )


def decide(s):
    optimum = min(OPTIONS, key=lambda k: ROUTES[k][s["scenario"]["preference"]])
    s.update(
        phase="decide_retell",
        chosenRoute=optimum,
        retellIndex=0,
        pendingClarification=None,
        asked=None,
        waitingRepair=False,
    )
    retell(s)


def completed(s):
    """Apply a single successful receipt. Never advance on generation or failure."""
    d = s["currentDirective"]
    intent = d["intent"]
    if not d["allowSpeech"]:
        return
    if intent == "workshop_offer":
        s["floorOwner"] = "student"
        return
    s["dialogue"].append({"role": "robot", "text": d["utteranceEn"], "id": d["directiveId"]})
    s["floorOwner"] = "student"
    if intent == "workshop_finish":
        s.update(phase="done", completed=True, floorOwner="none",confirmedRoute=s["chosenRoute"])
        s["nextPractice"] = "下次不看例句，独立复述改道方案" if s["scaffoldUsage"] else "换一个出行偏好，尝试给出两种建议"
        d["expectedNext"] = ["restart"]
        return
    if intent == "greet_and_state_need":
        s["needsShown"] += 1
        if s["needsShown"] == 1:
            emit(
                s, intent, "T02", "说明通行限制与偏好", "I need to avoid stairs. " + s["scenario"]["need"]
            )
            return
    elif intent == "accept_shared_map":
        s.update(shared=True, phase="explain")
        if not gaps(s):
            return decide(s)
        if s["unresolved"]:
            return clarify(s, "reference")
    elif intent == "ask_clarification":
        key = s["pendingClarification"]
        s["asked"] = key
        if key == "time" and s["scenarioId"] == "A":
            # The listener explicitly asked about Glass Hall. "It" can now refer to H.
            s["lastSubject"] = "H"
        s["attempts"][key] = s["attempts"].get(key, 0) + 1
    elif intent == "decide_and_retell":
        s["retellIndex"] += 1
        if s["retellIndex"] < 4:
            return retell(s)
    elif intent == "confirm_and_thank":
        s.update(phase="done", completed=True, floorOwner="none")
        s["nextPractice"] = (
            "换一种需求，先独立比较，再按需求助"
            if s["scaffoldExposure"]
            else "换一种需求，独立说明时间与距离取舍"
        )
        d["expectedNext"] = ["restart"]
        return
    d["expectedNext"] = ["confirm_or_correct"] if s["retellIndex"] == 4 else ["student_continues"]


TERM_EXPLANATIONS = {
    "step-free": "Step-free means there are no stairs or steps, so the path is flat or uses a ramp.",
    "orientation": "Orientation is the welcome session for new students, and I don't want to be late for it.",
    "ramp": "A ramp is a gentle slope instead of stairs, so it's easy to walk or roll luggage on.",
    "terrace": "Library Terrace is the left walkway with steps, so I need to avoid it.",
    "glass_hall": "Glass Hall is the covered indoor walkway on the right with no stairs.",
    "plaza": "Central Plaza is the open square ahead of Main Gate where the three paths split.",
}


def last_substantive_utterance(s):
    if s["retellIndex"] == 4 and s["chosenRoute"]:
        route = s["chosenRoute"]
        path = ROUTES[route]["path"]
        return (
            f"From the {NAMES[path[0]]}, I go straight to {NAMES[path[1]]}, "
            f"then take the {ROUTES[route]['side']} path via {NAMES[path[2]]} "
            f"to the {NAMES[path[3]]}, right?"
        )
    for item in reversed(s["trace"]):
        if item["allowSpeech"] and item["utteranceEn"] and item["intent"] not in (
            "repeat_utterance",
            "explain_meaning",
            "accept_shared_map",
        ):
            if item["intent"] == "greet_and_state_need" and s["needsShown"] >= 2:
                destination = NAMES[KB["destination"]]
                return (
                    f"I'm trying to get to the {destination}. "
                    f"I need to avoid stairs. {s['scenario']['need']}"
                )
            return item["utteranceEn"]
    destination = NAMES[KB["destination"]]
    return f"I'm trying to get to the {destination}. I need to avoid stairs. {s['scenario']['need']}"


def handle_listening_request(s, m):
    req = m.listeningRequest
    target = (m.listeningTarget or "").strip()
    destination = NAMES[KB["destination"]]
    base_line = last_substantive_utterance(s)

    if req == "repeat_slow":
        return emit(
            s,
            "repeat_utterance",
            "T07",
            "学生请求降低语速，以慢速重述并保留原教学状态",
            base_line,
            target="student",
            speech_rate=0.78,
        )

    if req == "repeat_part":
        if target == "destination":
            line = f"I want to go to the {destination}."
            reason = "学生核实目的地，局部重述目的地并回到原任务"
        elif target == "avoid":
            line = "I need to avoid stairs."
            reason = "学生核实避开条件，局部重述无台阶需求并回到原任务"
        elif target == "preference":
            line = s["scenario"]["need"]
            reason = "学生核实个人偏好，局部重述偏好并回到原任务"
        else:
            line = base_line
            reason = "学生请求局部重听，复述关键信息并回到原任务"
        return emit(
            s,
            "repeat_utterance",
            "T07",
            reason,
            line,
            target="student",
            speech_rate=0.88,
        )

    if req == "explain_term":
        if target in TERM_EXPLANATIONS:
            line = TERM_EXPLANATIONS[target]
            reason = f"学生请求解释词义（{target}），简明解释后返回原教学任务"
        else:
            line = f"In simple words: {base_line}"  # Never send a learner-provided term to TTS.
            reason = "学生请求解释表达含义，用更简单英文说明后返回原教学任务"
        return emit(
            s,
            "explain_meaning",
            "T07",
            reason,
            line,
            target="student",
            speech_rate=0.85,
        )

    if req == "rephrase":
        active_q = s["asked"] or s["pendingClarification"]
        if s["retellIndex"] == 4 and s["chosenRoute"]:
            route = s["chosenRoute"]
            line = (
                f"In short, I walk to Central Plaza, then use {NAMES[route]} "
                f"to reach the {destination}. Is that right?"
            )
        elif active_q == "time":
            line = "In simple words, which no-stairs path is quicker, and how many seconds faster is it?"
        elif active_q == "distance":
            line = (
                "In simple words, how many extra meters would the faster path add?"
                if s["scenario"]["preference"] == "seconds"
                else "In simple words, which no-stairs path has less walking?"
            )
        elif active_q == "distanceGap":
            line = "In simple words, how many meters longer is the farther step-free path?"
        elif active_q == "verify":
            wrong = next((k for k, v in s["expressedFacts"].items() if not v["correct"]), None)
            if wrong and (wrong in ("faster", "timeGap") or wrong.endswith(".seconds")):
                line = "Let's double-check the map times: which step-free path takes fewer seconds, and by how many seconds?"
            elif wrong and wrong.endswith((".side", ".stairs")):
                line = f"Let's double-check {NAMES[wrong[0]]} on the map: which side is it on, and does it have stairs?"
            else:
                line = "Let's double-check the walking distances in meters on the map."
        elif active_q == "reference":
            line = (
                f"Which way do I turn at Central Plaza if I go via {NAMES[s['candidate']]}?"
                if s["candidate"]
                else "Which route by name do you mean: Library Terrace, Market Ramp, or Glass Hall?"
            )
        elif active_q == "stairs":
            line = "I cannot use stairs. Which other route has no stairs?"
        elif active_q == "access":
            line = "Which of the three paths have stairs, and which ones have no stairs?"
        elif active_q == "plaza":
            line = "From Main Gate, how do I get to Central Plaza first?"
        elif active_q == "repair":
            line = "Which part of my route summary should I change?"
        elif active_q == "repeat":
            line = "I didn't catch your last sentence. Could you say that part again?"
        else:
            pref = (
                "I want to walk less."
                if s["scenario"]["preference"] == "meters"
                else "I'm late, so I want the fastest way."
            )
            line = f"I want to go to the {destination}, with no stairs. {pref}"
        return emit(
            s,
            "explain_meaning",
            "T07",
            "学生请求换种说法，用更简短的英文重述当前问题并保留原任务状态",
            line,
            target="student",
            speech_rate=0.85,
        )

    return emit(
        s,
        "repeat_utterance",
        "T07",
        "学生请求完整重听，原速复述上一句并保留原教学状态",
        base_line,
        target="student",
        speech_rate=1.0,
    )


def receipt(s, event):
    d = s["currentDirective"]
    if event.directiveId != d["directiveId"]:
        return False
    status = event.status
    if status == "retry" and d["status"] in ("failed", "cancelled"):
        emit(
            s,
            d["intent"],
            d["stepCode"],
            "重新尝试：" + d["reason"],
            d["utteranceEn"],
            d["mapFocus"],
            d["expectedNext"],
            target=d["attentionTarget"],
            speech_rate=d.get("speechRate", 1.0),
        )
        if s.get("workshop"):
            replacement = s["currentDirective"]
            replacement.update(gesture="rest", expression=d["expression"])
            if "agent" in d:
                replacement["agent"] = d["agent"]
            if "feedback" in d:
                replacement["feedback"] = d["feedback"]
        return True
    allowed = {"generated": ["sent"], "sent": ["running"], "running": ["completed"]}
    if d["status"] not in allowed:
        return False
    if status not in allowed[d["status"]] + ["failed", "cancelled"]:
        return False
    d["status"] = status
    s["robotBusySpeaking"] = status == "running" and d["allowSpeech"]
    if status == "completed":
        completed(s)
    return True


def resolve_reference(s, m, text, pointing):
    explicit = m.recommend or (m.named[0] if m.named else None)
    conflict = pointing and explicit and pointing != explicit
    if m.deictic or (conflict and (m.recommend or s["unresolved"])):
        s.update(
            unresolved=True,
            hadReference=True,
            recommendedRoute=None,
            candidate=None if conflict else pointing,
        )
    elif s["unresolved"]:
        route = explicit or (s["candidate"] if m.confirm and s["asked"] == "reference" else None)
        if route:
            s.update(unresolved=False, candidate=None, recommendedRoute=route)
            sample(s, "deictic_reference", text)
    elif m.recommend:
        s["recommendedRoute"] = m.recommend
    elif s["asked"] == "stairs" and explicit:
        s["recommendedRoute"] = explicit


async def student_turn(s, event, *, local_practice=False):
    text = event.text.strip()
    if local_practice:
        from .speaking_language import rules
        m, s["engine"] = rules(text, s), "rules"
    else:
        m, s["engine"] = await understand(text, s, getattr(event, "llmOverride", None))
    point = s["activePointing"]
    s.update(activePointing=None, hint=None, observation="")
    if s["dialogue"] and s["dialogue"][-1]["role"] == "robot":
        s["rounds"] += 1
    s["dialogue"].append({"role": "student", "text": text, "id": event.speechId})
    if m.listeningRequest:
        return handle_listening_request(s, m)
    if m.uncertainComparison:
        if event.continuing:
            return emit(s, "listen_and_react", "T07", "比较关系尚不确定，等学生继续说明")
        return clarify(s, "repeat", True)
    claims = record(s, m, text, event.speechId)
    if s["pendingClarification"] == "repeat" and m.yieldTurn:
        return clarify(s, "repeat", True)
    if s["retellIndex"] == 4:
        conflict = any(k != s["chosenRoute"] for k in m.named)
        if m.correct or conflict or gaps(s):
            s.update(phase="clarify", corrected=True, waitingRepair=True, retellIndex=0, chosenRoute=None)
            sample(s, "listener_retell_check", text)
            if event.continuing:
                return emit(s, "listen_and_react", "T08", "学生正在纠正回述，继续倾听")
            return clarify(s, "verify" if "verify" in gaps(s) else "repair", True)
        if m.confirm and not event.continuing:
            sample(s, "listener_retell_check", text)
            s.update(confirmedRoute=s["chosenRoute"], phase="decide_retell", pendingClarification=None)
            return emit(
                s, "confirm_and_thank", "T10", "学生明确确认完整走法", "Great, thanks for your help!"
            )
        return emit(s, "listen_and_react", "T10", "等待明确确认或纠正", wait=["confirm_or_correct"])
    resolve_reference(s, m, text, point)
    missing = gaps(s)
    old = s["pendingClarification"]
    if old not in missing:
        s["pendingClarification"] = None
    if event.continuing:
        if old == "reference" and not s["unresolved"]:
            s["phase"] = "explain"
        return emit(s, "listen_and_react", "T07", "学生仍在说明，保持倾听", focus=point)
    if m.help:
        s.update(phase="clarify", hint=KB["chunk"], scaffoldExposure=s["scaffoldExposure"] + 1)
        return emit(s, "yield_with_scaffold", "T09", "主动求助，只展示比较词块并交还话轮", target="pad")
    if m.invite and not s["shared"]:
        return emit(
            s,
            "accept_shared_map",
            "T07",
            "接受学生邀请，一起看图",
            m.acceptance + (" Could you point it out?" if s["invitePoint"] and missing else ""),
            target="pad",
        )
    if s["waitingRepair"] and not (m.named or m.plaza):
        return clarify(s, "repair", m.yieldTurn)
    if not missing:
        return decide(s)
    if m.yieldTurn:
        return clarify(s, missing[0], True)
    if s["unresolved"]:
        return clarify(s, "reference")
    if m.recommend or "verify" in missing or "stairs" in missing or s["asked"] or old or m.faster:
        # Once an actual question has been answered the conversational floor returns naturally.
        return clarify(s, missing[0], bool(s["asked"]))
    s["phase"] = "explain"
    if claims.get("T.stairs"):
        return emit(s, "listen_and_react", "T07", "左线信息正确，新生因台阶顾虑而侧头倾听", focus="T")
    emit(s, "listen_and_react", "T07", "倾听路线说明", focus=point or (m.named[-1] if m.named else None))
