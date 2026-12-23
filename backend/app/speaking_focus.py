"""Bounded practice with durable concept mastery. No model calls, transcripts or device actions."""

import json
import re
from uuid import uuid4

from fastapi import HTTPException

from . import speaking_workshop as course
from .speaking_language import numeric

# Each entry maps related checkpoints to one teachable distinction.
BANK = {
    "units": (
        "时间和距离的单位",
        "时间用 seconds，距离用 meters。",
        [
            ("The walk takes 30 ___.", "seconds", "meters"),
            ("The bridge is 80 ___ long.", "meters", "seconds"),
            ("We saved 15 ___ of travel time.", "seconds", "meters"),
            ("The detour adds 60 ___ to the distance.", "meters", "seconds"),
        ],
    ),
    "comparison": (
        "比较时间与距离",
        "faster 表示更快，farther 表示更远。",
        [
            ("It takes less time. It is ___.", "faster", "farther"),
            ("We walk an extra mile. We walk ___.", "farther", "faster"),
            ("The bus saves ten minutes. It is ___.", "faster", "farther"),
            ("The east gate is 50 meters ___ away.", "farther", "faster"),
        ],
    ),
    "direction": (
        "路线与方向",
        "Market Ramp 在中间，Glass Hall 在右边。",
        [
            ("To reach Glass Hall, take the ___ path.", "right", "middle"),
            ("Market Ramp is in the ___.", "middle", "right"),
            ("Which path leads to the ramp?", "middle", "right"),
            ("I see Glass Hall on my ___.", "right", "middle"),
        ],
    ),
    "destination": (
        "询问目的地",
        "where 问地点，when 问时间。",
        [
            ("___ are you going? To the library.", "Where", "When"),
            ("___ do you leave? At noon.", "When", "Where"),
            ("___ is your destination? The west gate.", "Where", "When"),
            ("___ do we meet? At nine.", "When", "Where"),
        ],
    ),
    "difference": (
        "计算路线差值",
        "用较大的数减去较小的数，保留对应单位。",
        [
            ("30 seconds vs 20 seconds. Difference?", "10 seconds", "50 seconds"),
            ("80 meters vs 60 meters. Difference?", "20 meters", "140 meters"),
            ("45 seconds vs 30 seconds. Difference?", "15 seconds", "75 seconds"),
            ("150 meters vs 110 meters. Difference?", "40 meters", "260 meters"),
        ],
    ),
}


def classify(key, text, scenario):
    t = numeric(text.lower())
    if "?" in t and key != "meet":
        return
    if (
        key == "meet"
        and re.search(r"\bwhen (?:are you going|do you want to go)\b", t)
        and "where" not in t
    ):
        return "destination", "when"
    if key in ("time", "distance", "impact"):
        seconds = key == "time" or (key == "impact" and scenario == "B")
        amounts = re.findall(r"\b(\d{1,4})\s*(seconds?|secs?|s|metres?|meters?|m)\b", t)
        if len(amounts) == 1:
            number, unit = amounts[0]
            if unit.startswith("s") != seconds:
                return "units", "seconds" if unit.startswith("s") else "meters"
            if int(number) != (10 if seconds else 40):
                return "difference", key
        if key in ("time", "distance"):
            wrong, right = ("farther", "faster") if seconds else ("faster", "farther")
            if re.search(rf"\b{wrong}\b", t) and right not in t:
                return "comparison", wrong
    if key in ("repair", "echo", "point", "brief") and not re.search(
        r"\b(?:not|never|isn't)\b", t
    ):
        if (
            re.search(r"\bglass hall\b", t)
            and "middle" in t
            and "right" not in t
            and "ramp" not in t
        ):
            return "direction", "middle"
        if "ramp" in t and "right" in t and "middle" not in t and "glass" not in t:
            return "direction", "right"


def observe(s, event, key, repairs):
    w = s["workshop"]
    if (
        event.confidence < 0.7
        or event.continuing
        or w.get("repairs", 0) <= repairs
        or course.matches(s, key, event.text)
    ):
        return
    issue = classify(key, event.text, s["scenarioId"])
    if not issue:
        return
    concept, signal = issue
    ctx = w.setdefault("focus", {"items": {}, "attempts": 0})
    ctx["dirty"] = True
    item = ctx["items"].setdefault(
        concept,
        {
            "errors": 0,
            "signals": {},
            "tasks": [],
            "streak": 0,
            "attempts": 0,
            "after": 0,
            "status": "watch",
        },
    )
    item["errors"] += 1
    item.pop("independent_lesson", None)
    item["signals"][signal] = item["signals"].get(signal, 0) + 1
    item["streak"] = 0
    if key not in item["tasks"]:
        item["tasks"].append(key)
    if item["errors"] >= 2 and item["status"] not in ("skipped", "deferred"):
        item["status"] = "priority"


def refresh(s):
    w = s.get("workshop") or {}
    ctx = w.get("focus")
    if not ctx:
        return
    ctx.pop("card", None)
    ctx["pendingVerification"] = [
        BANK[k][0] for k, item in ctx["items"].items() if item["status"] == "verify"
    ]
    if (
        w.get("quiet")
        or w.get("offer")
        or w.get("bonus")
        or s.get("completed")
        or s.get("speaking")
        or ctx["attempts"] >= 6
    ):
        return
    for concept, item in sorted(ctx["items"].items(), key=lambda p: -p[1]["errors"]):
        if item["status"] != "priority" or item["after"] > len(w["answers"]):
            continue
        label, _, bank = BANK[concept]
        n = item["attempts"]
        if n >= len(bank):
            item["status"] = "deferred"
            continue
        prompt, answer, other = bank[item.get("cursor", 0) % len(bank)]
        ctx["card"] = {
            "concept": concept,
            "label": label,
            "prompt": prompt,
            "choices": sorted([answer, other]),
            "errors": item["errors"],
            "streak": item["streak"],
        }
        break


def respond(s, text):
    w = s.get("workshop") or {}
    ctx = w.get("focus") or {}
    card = ctx.get("card")
    if (
        not card
        or w.get("quiet")
        or w.get("offer")
        or s.get("speaking")
        or s["floorOwner"] != "student"
        or s["currentDirective"]["status"] != "completed"
    ):
        raise HTTPException(409, "Practice unavailable")
    item = ctx["items"][card["concept"]]
    ctx["dirty"] = True
    if text == "skip":
        item["status"] = "skipped"
        ctx["feedback"] = "已跳过这组练习，继续主课。"
    else:
        if text not in card["choices"]:
            raise HTTPException(422, "Invalid practice choice")
        label, hint, bank = BANK[card["concept"]]
        correct = text == bank[item.get("cursor", 0) % len(bank)][1]
        item["cursor"] = item.get("cursor", 0) + 1
        item["attempts"] += 1
        ctx["attempts"] += 1
        item["streak"] = item["streak"] + 1 if correct else 0
        if not correct:
            item.pop("independent_lesson", None)
        if item["streak"] >= 2:
            item["status"] = "verify"
            ctx["feedback"] = label + " · 连续两题答对，接下来试着在主课中独立运用。"
        elif item["attempts"] >= len(bank) or ctx["attempts"] >= 6:
            item["status"] = "deferred"
            ctx["feedback"] = hint + " 先继续主课。"
        elif correct:
            item["after"] = min(len(w["answers"]) + 1, w["total"] - 1)
            ctx["feedback"] = "答对了，稍后再换一道题。"
        else:
            ctx["feedback"] = hint
    refresh(s)
    return True


# The empty owner is reserved for the legacy classroom. v1 owner IDs are nonempty.
# Keep only counts and rubric keys, never transcripts or answers.
def initialize(c):
    c.execute("""CREATE TABLE IF NOT EXISTS speaking_focus_memory(
        owner TEXT NOT NULL, student TEXT NOT NULL, source TEXT NOT NULL,
        revision TEXT NOT NULL, items TEXT NOT NULL,
        PRIMARY KEY(owner,student,source))""")


def load(c, owner, student, source):
    row = c.execute(
        """SELECT revision,items FROM speaking_focus_memory
        WHERE owner=? AND student=? AND source=?""",
        (owner, student, source),
    ).fetchone()
    return (row[0], json.loads(row[1])) if row else (None, {})


def persistent(s):
    w = s.get("workshop")
    return w and not w.get("demo") and not s.get("preview")


def restore(c, owner, s):
    if not persistent(s):
        return
    revision, items = load(c, owner, s["studentId"], s["source"])
    w = s["workshop"]
    if w.get("focus", {}).get("revision") == revision:
        return
    w.pop("focus", None)
    if items:
        w["focus"] = {"items": items, "attempts": 0, "revision": revision}
        for item in items.values():
            item.update(attempts=0, after=0)
        refresh(s)
    return True


def persist(c, owner, s):
    if not persistent(s):
        return
    ctx = s["workshop"].get("focus")
    if not ctx or not ctx.pop("dirty", False):
        return
    scope = owner, s["studentId"], s["source"]
    revision, _ = load(c, *scope)
    if ctx.get("revision") != revision:
        raise HTTPException(409, "Focus changed; reload lesson")
    items = {}
    for key, item in ctx["items"].items():
        data = {k: v for k, v in item.items() if k not in ("attempts", "after")}
        if data["status"] in ("deferred", "skipped"):
            data["status"] = "priority"
        items[key] = data
    ctx["revision"] = uuid4().hex
    c.execute(
        "INSERT OR REPLACE INTO speaking_focus_memory VALUES(?,?,?,?,?)",
        (*scope, ctx["revision"], json.dumps(items)),
    )


def verify(s, event, answer):
    """A distinct, unassisted application is required after the drills."""
    ctx = s["workshop"].get("focus")
    if not ctx or answer["assisted"] or answer["revised"] or event.confidence < 0.7:
        return
    key = answer["key"]
    if not course.matches(dict(s, activePointing=answer["point"]), key, event.text):
        return
    tokens = set(re.findall(r"[a-z]+", event.text.lower()))
    concepts = set()
    if key == "meet" and "where" in tokens:
        concepts.add("destination")
    if key in ("time", "distance", "impact"):
        seconds = key == "time" or (key == "impact" and s["scenarioId"] == "B")
        units = (
            {"seconds", "second"} if seconds else {"meters", "metres", "meter", "metre"}
        )
        if tokens & units:
            concepts.update(("difference", "units"))
        if (key == "time" and "faster" in tokens) or (
            key == "distance" and "farther" in tokens
        ):
            concepts.add("comparison")
    if key in ("repair", "echo", "brief", "point"):
        concepts.add("direction")
    for concept in concepts:
        item = ctx["items"].get(concept)
        if not item or item["status"] == "mastered":
            continue
        # Optional drills must not be the only way out of the review queue.
        previous = item.get("independent_lesson")
        if previous == s["sessionId"] and item["status"] != "verify":
            continue
        ctx["dirty"] = True
        if item["status"] == "verify" or previous:
            item.pop("independent_lesson", None)
            item["status"] = "mastered"
            ctx["feedback"] = BANK[concept][0] + " · 已独立运用，标记为已掌握。"
        else:
            item["independent_lesson"] = s["sessionId"]
