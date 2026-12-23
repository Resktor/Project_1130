"""Welcome desk evidence and follow-up policy. No model call or device I/O."""

from typing import TypedDict

from . import speaking_agent
from . import speaking_workshop as lesson


class NextSessionPlan(TypedDict):
    scenarioId: str
    scene: int
    title: str
    focusKey: str
    checkZh: str
    reasonZh: str
    supportZh: str


class SessionReflection(TypedDict):
    highlights: list[dict[str, str]]
    optimizations: list[dict[str, str]]
    weaknesses: list[str]
    nextSessionPlan: NextSessionPlan
    verificationZh: str


def plan_for(scenario, key, reason) -> NextSessionPlan:
    index, card = next(
        (i, c) for i, c in enumerate(lesson.cards(scenario)) if c.key == key
    )
    scene = index // 4
    return {
        "scenarioId": scenario,
        "scene": scene,
        "title": lesson.STAGES[scene],
        "focusKey": key,
        "checkZh": card.goal,
        "reasonZh": reason,
        "supportZh": "先独立回答，卡住时再点「给点提示」。",
    }


def personalize(s, previous_keys):
    """Only choose a focus evidenced in this lesson, preserving deterministic map checks."""
    review = s["reflection"]
    candidates = review["weaknesses"]
    if not candidates:
        return
    plan = review["nextSessionPlan"]
    focus = s.get("reviewFocus")
    if focus in candidates:
        reason = "结合本轮表现和学习记录，再独立核验这一步。"
    else:
        focus = next((key for key in candidates if key in previous_keys), None)
        reason = "连续两轮在这一步需要帮助，换个情境再独立试试。"
    if focus and focus != plan["focusKey"]:
        review["nextSessionPlan"] = plan_for(plan["scenarioId"], focus, reason)
        s["nextPractice"] = review["nextSessionPlan"]["checkZh"]


def reflect(s):
    if "workshop" not in s:
        return
    w = s["workshop"]
    answers = w["answers"]
    cards = {card.key: card for card in lesson.cards(s["scenarioId"])}
    # A retry is stronger evidence than seeing a prompt. Demo prompts by
    # themselves reveal nothing about the learner's difficulties.
    retries = [a for a in answers if a["revised"]]
    assisted = [
        a for a in answers if a["assisted"] and not a["revised"] and not w["demo"]
    ]
    targets = retries + assisted
    independent = [a for a in answers if not a["revised"] and not a["assisted"]]
    highlights = [
        {"quoteEn": speaking_agent.clean(a["text"]), "reasonZh": a["note"]}
        for a in independent[-2:]
    ]
    optimizations = []
    for answer in targets:
        key = answer["key"]
        card = cards[key]
        retry = answer.get("firstRetry")
        if retry:
            original = s["dialogue"][retry["turn"]]["text"]
        else:
            original = answer["text"]
        if retry and retry["kind"] == "map":
            # A correct utterance with a mismatched tap is not a language error.
            continue
        if original.strip().casefold() == card.example.casefold():
            continue
        reason = card.goal
        if key == "time":
            reason = "4 分 40 秒减去 4 分 30 秒，相差 10 秒。用 faster 说清哪条路更快。"
        elif key == "distance":
            reason = "340 米减去 300 米，相差 40 米。把路线、差值和米数放在一句里。"
        optimizations.append(
            {
                "originalEn": speaking_agent.clean(original),
                "improvedEn": card.example,
                "reasonZh": reason,
            }
        )
        if len(optimizations) == 2:
            break

    previous = s.get("practicePlan")
    verification = ""
    if previous and "previousSessionId" in s:
        checked = next(
            (a for a in answers if a["key"] == previous.get("focusKey")), None
        )
        if checked is not None:
            result = (
                "借助提示完成"
                if checked["assisted"]
                else "修正后完成"
                if checked["revised"]
                else "首次独立完成"
            )
            verification = f"上轮目标 · {result}。{checked['note']}"

    scenario = "B" if s["scenarioId"] == "A" else "A"
    if targets:
        focus = targets[0]
        reason = (
            "这一步你修正后做到了，换个需求再试一次。"
            if retries
            else "这一步用过提示，换个需求试着自己说。"
        )
        if (focus.get("firstRetry") or {}).get("kind") == "map":
            reason = "刚才指图需要调整。下一轮先点准路线，再说出对应的地名。"
        key = focus["key"]
    else:
        key = "detour" if previous and previous["scene"] == 2 else "time"
        reason = (
            "这轮有演示提词，下一轮试着不看例句。"
            if w["demo"]
            else "这轮都能独立回答，换个需求试试新任务。"
        )
    plan = plan_for(scenario, key, reason)
    s["reflection"] = SessionReflection(
        highlights=highlights,
        optimizations=optimizations,
        weaknesses=[a["key"] for a in targets],
        nextSessionPlan=plan,
        verificationZh=verification,
    )
    s["nextPractice"] = plan["checkZh"]
