"""A ten-minute guided campus exchange. Each checkpoint needs a learner response."""
from dataclasses import dataclass, replace
import re

from .speaking_language import numeric, rules


@dataclass(frozen=True)
class Card:
    key: str
    line: str
    goal: str
    example: str
    face: str
    gesture: str = "rest"
    focus: str | None = None
    evidence: str | None = None


STAGES = ("接待新生", "指图带路", "比较与纠错", "交换角色", "临时改道")
MINUTES = (2, 2, 2, 2, 2)
FINISH = "Made it! Thanks for finding another way. I can get there on my own now."
SUPPORT = "Let's try that together. Use the words on the map, and make it your own."
REPAIR = "I'm not quite sure I followed. Could you try that part again?"
POINT = "Could you tap that path on the map and tell me its name?"
EXPLAIN = "Step-free means there are no stairs or steps, so the path is flat or uses a ramp."


def cards(scenario):
    rush = scenario == "B"
    first, other = ("H", "R") if rush else ("R", "H")
    name, side = ("Glass Hall", "right") if rush else ("Market Ramp", "middle")
    backup, turn = ("Market Ramp", "middle") if rush else ("Glass Hall", "right")
    reason = "faster" if rush else "shorter"
    need = "Time matters most. I'm late for orientation!" if rush else "I'd rather walk less. This bag is heavy!"
    cost = "ten seconds longer" if rush else "forty meters farther"
    route, comparison = "route_explanation", "time_comparison"
    check, reference = "listener_retell_check", "deictic_reference"
    return [
        Card("meet", "Hi! It's my first day here. Could you help me?", "打招呼，主动询问新生想去哪里。",
             "Welcome! Where would you like to go?", "smile", "arm_invite"),
        Card("access", "Thanks for asking! I'm going to the Student Center with this big suitcase.",
             "听到行李这个线索，问她是否方便走楼梯。", "Can you use the stairs with your suitcase?", "listening_blink"),
        Card("priority", "Good question. Stairs would be hard with this bag. Do I have a choice?",
             "问她更看重少走路，还是早点到。", "Do you prefer a shorter walk or a faster route?", "curious", "tilt"),
        Card("recap", need + " Can we check the plan before we go?",
             "复述目的地、无台阶需求和她的优先考虑。", f"You need a {reason} step-free route to the Student Center.", "expectant"),
        Card("start", "That's exactly what I need! From the Main Gate, which way do we go?",
             "从校门出发，说清方向和第一个地标。", "Go straight to Central Plaza.", "grin", "nod", "G", route),
        Card("stairs", "Straight to Central Plaza. Got it! The left path looks short. Should we take it?",
             "解释图书馆平台为什么不适合拖行李。", "Library Terrace has stairs.", "thinking", "rest", "T", route),
        Card("options", "Oh, those steps would be tricky! Which two paths can I use instead?",
             "给出两条无台阶路线的名称和共同特点。", "Market Ramp and Glass Hall are both step-free.", "surprise", "shake", "T", route),
        Card("point", "Two paths with no stairs! Can you point out the ramp and tell me where it is?",
             "点选地图上的坡道，再用英语告诉我它在什么位置。", "Market Ramp is the middle path.", "curious", "left_invite", None, reference),
        Card("time", "Ah, the middle path! Which route saves time, and how much?",
             "比较两条路线，给出准确的时间差。", "Glass Hall is ten seconds faster than Market Ramp.", "reader_glasses", "rest", None, comparison),
        Card("distance", "So Glass Hall saves ten seconds! Which path is longer, and by how many meters?",
             "说出哪条路更远、远多少米。", "Glass Hall is forty meters longer than Market Ramp.", "proofread", "rest", None, comparison),
        Card("choice", "Forty extra meters for ten seconds. Which would you pick for me, and why?",
             "结合刚才的偏好推荐路线，说明理由。", f"I recommend {name} because it's {reason}.", "thinking", "arm_invite", None, comparison),
        Card("repair", f"{name} fits my plans. So I turn left at the plaza for {name}, right?",
             "悟空记反了方向。礼貌纠正，并重说路线名称和方向。", f"Not quite. Take the {side} path via {name}.", "expectant", "rest", "T", check),
        Card("switch", f"Good catch! The {side} path, not the left. Let's switch roles. Ask me how to get to the Student Center.",
             "现在你是新生。用完整问句向向导问路。", "How can I get to the Student Center?", "clever", "arm_praise"),
        Card("follow", "Of course! Walk straight to Central Plaza. What kind of path do you need?",
             "告诉向导你要避开台阶，并询问可走的路线。", "I need to avoid stairs. Which path can I take?", "listening_blink", "rest", "P"),
        Card("details", f"No stairs? Take the {side} path through {name}. What else would you like to know?",
             "追问这条路要走多长时间或多远。", "How long does it take?", "cool", "rest", first),
        Card("echo", ("Four minutes and thirty seconds. It's three hundred and forty meters." if rush else
                      "Four minutes and forty seconds. It's three hundred meters.") + " Could you repeat the directions in your own words?",
             "按向导刚才的说明，从广场开始，复述分支方向、路线和目的地。", f"At Central Plaza, take the {side} path via {name} to the Student Center.", "reflect", "rest", None, check),
        Card("detour", f"You got the turns right! You're the guide again. Oh no, {name} is closed! Which step-free path is open?",
             f"突发情况：{name} 封路。回到志愿者角色，点选替代路线并说出名称。", f"Let's take {backup} instead.", "surprise", "tilt", first, reference),
        Card("impact", ("Market Ramp is open! How much longer will it take?" if rush else
                       "Glass Hall is open! How much farther will I walk?"),
             "说明改道后多花的时间或多走的距离，带上单位。", f"It's {cost}.", "determined", "rest", other, comparison),
        Card("brief", f"I can manage {cost}. My friend's at the gate. Can you give us the new directions from there?",
             "独立带路，从校门经广场，说明新分支方向、路线名和终点。", f"From the Main Gate, go to Central Plaza. Take the {turn} path via {backup} to the Student Center.", "reader_glasses", "left_invite", None, route),
        Card("verify", f"I can follow that! Straight to the plaza, then the {turn} path via {backup} to the Student Center. Right?",
             "核实改道后的走法，明确确认并友好道别。", "That's right. Have a great day!", "smile", "rest", other, check),
    ]


def steps_for(s):
    """A focused round reuses one complete scene, with its own opening context."""
    steps = cards(s["scenarioId"])
    plan = s.get("practicePlan")
    if not plan:
        return steps
    scene = plan["scene"]
    steps = steps[scene * 4:scene * 4 + 4]
    rush = s["scenarioId"] == "B"
    preference = "I'm in a hurry." if rush else "I'd like to walk less."
    route = "Glass Hall" if rush else "Market Ramp"
    opening = [
        steps[0].line,
        f"I need a step-free path to the Student Center. {preference} Which way from the Main Gate?",
        f"I can't take stairs. {preference} Between Glass Hall and Market Ramp, which is faster and by how much?",
        "I'll be the guide. Ask me how to get to the Student Center.",
        f"We were going to take {route} to the Student Center, but it's closed! Which step-free path is open?",
    ][scene]
    steps[0] = replace(steps[0], line=opening)
    return steps


def finish_line(s):
    scene = s.get("practicePlan", {}).get("scene", 4)
    if scene == 4:
        return FINISH
    if scene == 3:
        return "That's right! Enjoy your visit to the Student Center."
    route = "Glass Hall" if s["scenarioId"] == "B" else "Market Ramp"
    return f"Thanks! I'll take {route} to the Student Center."


# Only offer the clue for the current difficulty. Never count a model answer
# or a map tap on its own as a completed learner response.
CLUES = {
    "recap": ("What do I need to avoid? And what matters most to me?", "目的地、台阶和偏好，三个信息都要提到。"),
    "stairs": ("Look at the left path. What might be difficult with a suitcase?", "注意最左边路线上的台阶。"),
    "time": ("Compare four minutes thirty with four minutes forty. Which is faster, and by how many seconds?", "把两条路线的时间换算成秒，再比较。"),
    "distance": ("One path is three hundred meters. The other is three forty. Which is longer, and by how much?", "用 longer 或 shorter 比较，再给出相差的米数。"),
    "choice": ("Remember my first request. Would you choose the same path for everyone?", "把新生最初的偏好和你的推荐连起来。"),
    "repair": ("I said left. Is that the right direction for this path?", "重新说出方向和路线名。"),
    "echo": ("Start at the plaza. Which way do you take, and where do you end up?", "按广场、方向、路线名、终点的顺序复述。"),
    "brief": ("Let's trace it from the gate. Where do we turn, and which path is still open?", "从校门讲起，别忘了提到广场、方向、可通行的路线和终点。"),
    "verify": ("Did I get it right? Let's say goodbye before I go.", "先确认走法，再用一句英语道别。"),
}


FIX_TIME = "That's it! Ten seconds, not a huge difference. Which path is longer, and by how many meters?"
FIX_DISTANCE = "Now the numbers add up! Which route would you recommend for me, and why?"
FIX_MAP = "There it is, right in the middle! Which route saves time, and how much?"
PARTIAL = {
    "time": ("You've got the faster route. How many seconds does it save?", "更快的路线说对了。还差具体的秒数。"),
    "distance": ("You've got the longer route. How many extra meters is that?", "距离关系说对了。再补上相差的米数。"),
}
NUMBER = {
    "time": ("You've got the faster route. Check the seconds once more.", "更快的路线说对了，再算一次时间差。"),
    "distance": ("Right route! Could you check the difference in meters?", "更远的路线说对了，再核对米数。"),
}
MAP_LINES = {
    "closed": ("That path is closed. Can you show me the other step-free path?", "这里正在维修。找找另一条没有台阶的路。"),
    "stairs": ("That's the path with steps. Where could I roll my suitcase?", "这条路有台阶。再找一条能拖行李的路。"),
    "ramp": ("That's Glass Hall. Could you show me the ramp instead?", "你指的是玻璃连廊。试试点选坡道。"),
}
NUDGE = {
    "meet": ("Try asking where I'm going.", "先问目的地，可以用 Where 开头。"),
    "access": ("Think about my suitcase. What could you ask about stairs?", "留意行李这个线索，问我能否走楼梯。"),
    "priority": ("You could ask if I'm in a hurry.", "试着用 Do you prefer… 来问我的偏好。"),
    "start": ("Which landmark is straight ahead of the gate?", "先说方向，再说校门正前方的地标。"),
    "options": ("Which two paths have no stairs? Could you name both?", "说出两条路线的英文名，补上它们的共同特点。"),
    "point": ("Where is the ramp? Tell me its name and position.", "说出坡道的名称，以及它在三条路中的位置。"),
    "switch": ("You're the visitor now. Where do you want to go?", "你现在是新生，问我怎么到学生活动中心。"),
    "follow": ("Tell me what you need to avoid, then ask for a path.", "把避开台阶的需求放进问句。"),
    "details": ("Try asking how far it is, or how long it takes.", "可以用 How far 或 How long 追问。"),
    "detour": ("What is the name of the open path you picked?", "说出你刚刚点选的替代路线。"),
    "impact": ("What changes on the new route? Remember the unit.", "说清多花多少秒或多走多少米，注意单位。"),
}


def voice_lines():
    yield from (FIX_TIME, FIX_DISTANCE, FIX_MAP)
    for table in (PARTIAL, NUMBER, MAP_LINES, NUDGE):
        for line, _ in table.values():
            yield line
    for line, _ in CLUES.values():
        yield line
    yield from (FINISH, SUPPORT, REPAIR, POINT, EXPLAIN)
    for scenario in ("A", "B"):
        for card in cards(scenario):
            yield card.line


def target(s, key):
    if key == "point":
        return "R"
    if key == "detour":
        return "R" if s["scenarioId"] == "B" else "H"


def matches(s, key, answer):
    t = numeric(answer.lower().replace("’", "'").replace("-", " "))
    m = rules(answer, s)
    rush = s["scenarioId"] == "B"

    def has(pattern):
        return bool(re.search(r"\b(?:" + pattern + r")\b", t))

    question = "?" in t or has("how|where|what|which|would|could|can|is there|do you|are you")
    destination = has("student cent(?:er|re)")
    steps = has("stairs?|steps?|accessible")
    free = has("step free|stair free|no (?:stairs|steps)|avoid (?:the )?(?:stairs|steps)|without (?:any )?(?:steps|stairs)|accessible")
    quick = has("fast(?:er|est)?|quick(?:er|est)?|hurry|late|less time|save time|sooner")
    short = has("short(?:er|est)?|less walking|walk less|less distance|fewest steps")
    ramp = has("market ramp|ramp")
    glass = has("glass hall|glass corridor")
    name, backup = (glass, ramp) if rush else (ramp, glass)
    right = has("right|right hand")
    middle = has("middle|central path|center path|centre path")
    side, detour = (right, middle) if rush else (middle, right)
    reason = quick if rush else short
    negative = has("don't|do not|not take|wouldn't|isn't|is not|can't|cannot|never")
    if key in ("time", "distance") and (negative or m.uncertainComparison):
        return False
    if target(s, key) and s["activePointing"] != target(s, key):
        return False
    if key == "time":
        return m.faster == "H" and m.timeGap == 10
    if key == "distance":
        return m.farther == "H" and m.distanceGap == 40
    if key in ("echo", "brief", "repair"):
        if right and middle:
            return False
        correct = (detour and backup and not name) if key == "brief" else (side and name and not backup)
        if negative or not correct or (has("left") and not has("not (?:the )?left")):
            return False
        if key == "repair":
            return True
        return has("plaza") and destination and (key != "brief" or has("(?:main )?gate"))
    return {
        "meet": question and has("where|destination|going|headed|heading|looking for|trying to (?:get|go)"),
        "access": question and steps,
        "priority": question and (quick or short or has("distance|time|speed|prefer|priority")),
        "recap": destination and free and reason and not negative,
        "start": has("plaza") and has("straight|ahead|forward|directly") and not negative,
        "stairs": has("library|terrace|left") and has("stairs?|steps?") and not has("step free|no stairs|no steps|without stairs|does not have|doesn't have"),
        "options": ramp and glass and free and not negative,
        "point": ramp and middle and not right and not glass and not has("left") and not negative,
        "choice": name and reason and not negative and not has("left|library terrace") and (not backup or m.recommend == ("H" if rush else "R")),
        "switch": destination and question and has("where|how|directions|way|route|show|reach"),
        "follow": question and (free or (steps and negative)),
        "details": question and has("how (?:far|long|much time|many)|distance|minutes|time|met(?:er|re)s"),
        "detour": backup and not negative and not has("left|library terrace") and (not name or m.recommend == target(s, key)),
        "impact": not negative and (has("10 (?:seconds?|s)") and has("longer|more|extra|additional|slower")
                    if rush else has("40 (?:met(?:er|re)s?|m)") and has("more|extra|farther|further|longer|additional")),
        "verify": m.confirm and not m.correct and not negative and not name and has("bye|goodbye|welcome|luck|enjoy|see you|take care|great day|nice day|good day|safe trip|have fun"),
    }[key]


def praise(s, key):
    rush = s["scenarioId"] == "B"
    route, turn = ("Glass Hall", "右边") if rush else ("Market Ramp", "中间")
    backup = "Market Ramp" if rush else "Glass Hall"
    return {
        "meet": "你先问了目的地，让我有机会说清需求。",
        "access": "你注意到了行李，主动问我能不能走楼梯。",
        "priority": "你问到了选路的关键：我更在意时间还是距离。",
        "recap": "目的地、无台阶和出行偏好都说到了。",
        "start": "直走到中央广场，方向和地标都很清楚。",
        "stairs": "你发现了左路的台阶，我就不用拖着行李上楼了。",
        "options": "两条能拖行李的路线都找到了。",
        "point": "你指的中线和说的 Market Ramp 对上了。",
        "time": "Glass Hall 快 10 秒，路线和时间差都对了。",
        "distance": "两条路差 40 米，你说清了哪条更远。",
        "choice": f"你推荐了 {route}，符合我想{'早点到' if rush else '少走路'}的需求。",
        "repair": f"你纠正了我记错的方向，{route} 在{turn}。",
        "switch": "换成新生以后，你能自己问到学生活动中心的走法了。",
        "follow": "你在追问路线时说明了要避开台阶。",
        "details": "你追问了具体的路程信息，方便判断能否按时到达。",
        "echo": f"你把广场、{turn}的 {route} 和终点串起来了。",
        "detour": f"你指对了仍然通行的 {backup}，也说对了名称。",
        "impact": "改道后要" + ("多花 10 秒。" if rush else "多走 40 米。") + "你把变化说清楚了。",
        "brief": "从校门到终点，你把改道后的关键地标和转向都说全了。",
        "verify": "你核对了新路线，还用英语道了别。",
    }[key]


def annotate(s, kind, note):
    d = s["currentDirective"]
    d["feedback"] = {"kind": kind, "note": note}
    d["reason"] = note


HELP_LINES = {
    "hands": "I see your hands up. Would you like a hint?",
    "map": "Would you like a clue about where to point?",
    "edits": "Would it help if I started the sentence?",
    "numbers": "Shall we compare the numbers together?",
    "retry": "Shall we try this in smaller steps?",
    "idle": "Take your time. Would you like a small hint?",
}


def offer_help(s, trigger, emit):
    """Offer once per task, without grading, exposing an answer or changing the lesson line."""
    w = s["workshop"]
    key = w.get("bonus") or w["key"]
    if not trigger or w.get("offeredFor") == key or w.get("assistance") or w.get("offer"):
        return False
    if trigger == "map" and (w.get("mapNote") or {}).get("match") is not False:
        return False
    if trigger == "retry" and w.get("attempts", 0) < 2:
        return False
    if trigger == "hands":
        line, note, face = HELP_LINES["hands"], "举手了，需要一点提示吗？", "smile"
    elif trigger == "map" or (w.get("pointRequired") and not s["activePointing"]):
        line, note, face = HELP_LINES["map"], "需要我提醒你看地图的哪里吗？", "curious"
    elif trigger == "edits":
        line, note, face = HELP_LINES["edits"], "要我帮你起个头吗？", "listening_blink"
    elif key in ("time", "distance", "impact", "deadline", "trade"):
        line, note, face = HELP_LINES["numbers"], "要一起核对数字吗？", "reader_glasses"
    elif trigger == "retry":
        line, note, face = HELP_LINES["retry"], "要把这道题拆成小步骤吗？", "clever"
    else:
        line, note, face = HELP_LINES["idle"], "慢慢想，需要一点提示吗？", "expectant"
    w.update(offeredFor=key, offer={"trigger": trigger, "note": note})
    emit(s, "workshop_offer", "T08", note, line, speech_rate=.86)
    s["currentDirective"].update(gesture="rest", expression=face, trigger=trigger)
    return True


def map_feedback(s):
    w = s.get("workshop")
    if not w or not w.get("pointRequired"):
        return
    selected = s["activePointing"]
    if selected is None:
        w["mapNote"] = None
    elif selected == target(s, w["key"]):
        w["mapNote"] = {"match":True, "note":"指对了！再用英语说给我听。"}
    else:
        problem = "closed" if selected == w["closed"] else "stairs" if selected == "T" else "ramp"
        w["mapNote"] = {"match":False, "note":MAP_LINES[problem][1]}


REVISED_LINES = {"point": FIX_MAP, "time": FIX_TIME, "distance": FIX_DISTANCE}


def upcoming_line(s):
    """Only public lesson text. A bonus turn resumes at the next unanswered card."""
    w = s["workshop"]
    steps = steps_for(s)
    bonus = w.get("bonus")
    index = len(w["answers"]) + int(not bonus)
    if index >= len(steps):
        return finish_line(s)
    last = w["answers"][-1] if bonus else w
    if last.get("revised"):
        return REVISED_LINES.get(last["key"], steps[index].line)
    return steps[index].line


def prompt(s, emit):
    lesson = s["workshop"]
    index = len(lesson["answers"])
    steps = steps_for(s)
    if index == len(steps):
        detour = target(s, "detour")
        s["chosenRoute"] = detour if lesson["scene"] == 4 else ("H" if s["scenarioId"] == "B" else "R")
        s["phase"] = "decide_retell"
        emit(s, "workshop_finish", "T10", "本轮任务完成，确认走法", finish_line(s))
        s["currentDirective"].update(gesture="nod", expression="heart")
        return
    card = steps[index]
    scene = s["practicePlan"]["scene"] if "practicePlan" in s else index // 4
    lesson.update(index=index, total=len(steps), scene=scene, title=STAGES[scene], minutes=MINUTES[scene],
                  key=card.key, goal=card.goal, line=card.line, example=card.example, assistance=None, mapNote=None, partial=None,
                  pointRequired=bool(target(s, card.key)), closed=("H" if s["scenarioId"]=="B" else "R") if scene==4 else None)
    s.update(phase="explain", needsShown=2, activePointing=None, hint=None)
    line, face, move = card.line, card.face, card.gesture
    if lesson["answers"]:
        answer = lesson["answers"][-1]
        if answer.get("revised"):
            line = REVISED_LINES.get(answer["key"], line)
            face = {"point": "grin", "time": "energized", "distance": "cool"}.get(answer["key"], "clever")
            if move == "rest":
                move = "arm_praise" if answer["key"] == "time" else "nod"
        elif answer["key"] == "point":
            face, move = "grin", "nod"
        elif answer["key"] == "time":
            face = "cool"
        elif answer["key"] == "follow":
            move = "nod"
        elif answer["key"] == "detour":
            face = "clever"
        elif answer["key"] == "brief":
            face, move = "energized", "nod"
    lesson["line"] = line
    emit(s, "workshop_prompt", "T07", card.goal, line, card.focus)
    s["currentDirective"].update(gesture=move, expression=face)


def gap_only(key, text):
    # Only a bare quantity, and only after the learner established the direction.
    unit = r"(?:seconds?|secs?|s)" if key == "time" else r"(?:metres?|meters?|m)"
    m = re.fullmatch(r"(?:actually,? |it's |by |about )?(\d+)\s*" + unit, numeric(text))
    return int(m[1]) if m else None


def repair(s, card, t, emit, help_requested):
    w, key = s["workshop"], card.key
    line, note = CLUES.get(key, NUDGE.get(key, (REPAIR, "还差一点，请再试一次。")))
    kind, face, gesture = "retry", "thinking", "rest"
    point = s["activePointing"]
    if help_requested:
        kind, face, line, note = "hint", "clever", SUPPORT, "给你一个例句，试着换成自己的说法。"
    elif target(s, key) and point != target(s, key):
        if not point:
            line, note = POINT, "点一下地图上的对应路线，再告诉我它的名字。"
        else:
            problem = "closed" if point == w["closed"] else "stairs" if point == "T" else "ramp"
            line, note = MAP_LINES[problem]
        kind, face = "map", "surprise" if point else "curious"
    elif key in ("time","distance"):
        meaning = rules(t, s)
        direction = meaning.faster if key == "time" else meaning.farther
        amount = meaning.timeGap if key == "time" else meaning.distanceGap
        if direction == "H" and not meaning.uncertainComparison and not re.search(r"\b(?:not|never|isn't|can't)\b", t.lower()):
            w["partial"] = t
            line, note = (NUMBER if amount is not None else PARTIAL)[key]
            kind = "number" if amount is not None else "partial"
        elif direction:
            w["partial"] = None
        elif w["partial"]:
            line, note = NUMBER[key]
            kind = "number"
        face = "proofread" if kind != "partial" else "listening_blink"
    elif key in ("choice","repair","echo","brief"):
        face = "reflect"
    elif key in ("access","priority","recap","meet"):
        face = "curious"
    # One small listening gesture per correction, never loop it on retries.
    if not w["attempted"] and kind == "number":
        gesture = "tilt"
    if help_requested or w["attempted"]:
        if not w["assistance"]:
            s["scaffoldExposure"] += 1
        w["assistance"] = card.example
        if kind == "retry":
            line, face = SUPPORT, "clever"
    if not help_requested:
        w.setdefault("firstRetry", {"turn": len(s["dialogue"]) - 1, "kind": kind})
        w["repairs"] += 1
        w["revised"] = True
    w["attempted"] = True
    emit(s, "workshop_repair", "T08", note, line)
    s["currentDirective"].update(gesture=gesture,expression=face)
    annotate(s,kind,note)


def control(s, event, emit):
    t, w = event.text.strip(), s["workshop"]
    text = t.lower().strip(" .?!")
    if text in ("could you say that again", "could you speak more slowly", "say that again", "repeat", "slow down"):
        slow = "slow" in text
        note = "放慢一点，听听刚才的问题。" if slow else "再听一遍，任务进度会保留。"
        emit(s,"repeat_utterance","T08",note,w["line"],speech_rate=.78 if slow else .9)
        annotate(s,"slow" if slow else "repeat",note)
        return True
    if not w.get("agent") and "what do you mean by step-free" in text:
        emit(s,"explain_meaning","T08","解释无台阶",EXPLAIN,speech_rate=.85)
        annotate(s,"meaning","Step-free 指不用走台阶。")
        return True
    if event.continuing:
        emit(s,"listen_and_react","T07","等待学生说完")
        annotate(s,"listen","我在听，你接着说。")
        return True
    return False


def respond(s, event, emit, sample):
    if control(s,event,emit):
        return
    t, w = event.text.strip(), s["workshop"]
    card = steps_for(s)[w["index"]]
    text = t.lower().strip(" .?!")
    s["engine"] = "rules"
    if text in ("can you help me", "help", "give me a hint"):
        return repair(s,card,t,emit,True)
    s["dialogue"].append(dict(role="student",text=t,id=event.speechId))
    s["rounds"] += 1
    gap = gap_only(card.key,text) if w.get("partial") else None
    filled = gap is not None and gap == {"time":10,"distance":40}.get(card.key)
    if not filled and not matches(s,card.key,t):
        return repair(s,card,t,emit,False)
    answer = (w["partial"] + " → " + t) if filled else t
    accept(s, card, answer, emit, sample, praise(s,card.key))


def accept(s, card, answer, emit, sample, note, *, advance=True):
    w = s["workshop"]
    helped, revised = bool(w.pop("hintUsed", False) or w["assistance"] or w.get("demo")), bool(w.get("revised"))
    if helped:
        s["scaffoldUsage"] += 1
    kind = "guided" if helped else "fixed" if revised else "success"
    if card.evidence:
        was_helped = s["learningEvidence"][card.evidence]["performance"] == "assisted"
        sample(s,card.evidence,answer,helped or was_helped)
        if revised:
            s["learningEvidence"][card.evidence]["revised"] = True
    w["answers"].append(dict(key=card.key,goal=card.goal,text=answer,assisted=helped,
                             revised=revised,point=s["activePointing"],note=note))
    if "firstRetry" in w:
        w["answers"][-1]["firstRetry"] = w.pop("firstRetry")
    w.update(attempted=False,revised=False,assistance=None,mapNote=None,partial=None)
    if card.key == "repair" or revised:
        s["corrected"] = True
    if card.key == "point":
        s["hadReference"] = True
    if advance:
        prompt(s,emit)
        annotate(s,kind,note)
