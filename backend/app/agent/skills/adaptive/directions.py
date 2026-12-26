"""Verify the journey in a campus answer, including what the speaker rules out."""

import re

from ....speaking_language import rules
from .curriculum import Grade, words
from .route_claims import NEGATIVE, UNCERTAIN

DIRECTIONS = {"start", "point", "repair", "echo", "brief", "detour", "verify"}
UNCLEAR = Grade(
    None,
    "unresolved",
    "我还不能确认你的指路意思。请直接说清要走的路和方向，这次不计入对错。",
)
REVERSED = Grade(False, "direction", "走反了。请从校门往中央广场走，终点是学生中心。")
WRONG_ROUTE = Grade(
    False, "route", "说出的走法和路线不符。请核对路线名称、方向和通行条件。"
)
AVOID = r"(?:avoid|skip|bypass|stay away from|instead of|rather than|never|not|don't|can't|shouldn't|wouldn't)"
TRAVEL = r"(?:take|choose|use|follow|walk|go|head|turn|try|recommend|suggest)"


def _start(text):
    if "plaza" not in text:
        return UNCLEAR
    if re.search(
        r"\b(?:from (?:the )?plaza|to (?:the )?gate|away from (?:the )?plaza)\b", text
    ):
        return REVERSED
    if NEGATIVE.search(text) or re.search(
        r"\b(?:avoid|skip|bypass|past|left|right|back|nowhere)\b", text
    ):
        return Grade(False, "direction", "请说清从校门到第一个地标的直行方向。")
    if re.search(
        r"\b(?:(?:straight(?: ahead)?|ahead|forward|directly) "
        r"(?:(?:to|towards?|(?:until you|and you'll) (?:see|reach|get to)) )?(?:the )?plaza"
        r"|plaza (?:is )?(?:just )?straight ahead)\b",
        text,
    ):
        return Grade(True, "direction", "直走到中央广场，方向和地标都很清楚。")
    return UNCLEAR


def _expected(facts, key):
    """Both the map selection and the written answer use this pinned route."""
    routes = [
        r
        for r in facts["routes"]
        if (key == "point" or not r["stairs"])
        and r.get("id") != facts.get("closed", "")
    ]
    if "name" in facts:  # Alternative practice and older saved tasks without IDs.
        return next((r for r in routes if r["name"] == facts["name"]), None)
    if facts.get("point"):
        return next((r for r in routes if r["id"] == facts["point"]), None)
    metric = facts.get("metric", "seconds" if facts["scenario"] == "B" else "meters")
    # After the closure the student must give the *other* set of directions.
    return (max if key in ("brief", "verify") else min)(
        routes, key=lambda r: r[metric], default=None
    )


def _mark(text, facts, route):
    """Only introduce markers after normalising to plain spoken words."""
    text = re.sub(r"\b(?:central|cent(?:er|re)) path\b", "middle path", text)
    text = re.sub(r"\b(left|right) hand\b", r"\1", text)
    for row in facts["routes"]:
        name = re.escape(row["name"].casefold())
        if row["name"] == "Market Ramp":
            name = r"(?:market )?ramp"
        if row["name"] == "Glass Hall":
            name = r"glass (?:hall|corridor)"
        same = row == route
        marker = "<route>" if same else "<stairs>" if row["stairs"] else "<other>"
        text = re.sub(r"\b" + name + r"\b", marker, text)
        text = re.sub(
            r"\b" + re.escape(row["side"]) + r"\b",
            "<side>" if same else "<wrong>",
            text,
        )
    return text


def _journey(text, key):
    # A purpose clause can name the destination before the instructions.
    if text.startswith(("to get to the center ", "to reach the center ")):
        text = text.split("center ", 1)[1] + " to the center"
    # "Go to the Student Center via Glass Hall" describes the same leg as
    # "Go via Glass Hall to the Student Center".
    text = re.sub(
        r"\bto (?:the )?center ((?:via|through|along) (?:the )?<route>)",
        r"\1 to the center",
        text,
    )
    stops = re.findall(r"\b(?:gate|plaza|center)\b|<route>", text)
    required = ["plaza", "<route>", "center"]
    if key == "brief" or "gate" in stops:
        required.insert(0, "gate")
    if not set(required).issubset(stops) or len(stops) != len(required):
        return UNCLEAR
    if stops != required or re.search(
        r"\b(?:from (?:the )?center|to (?:the )?gate)\b", text
    ):
        return REVERSED
    if not re.search(r"\b" + TRAVEL + r"\b", text) or not re.search(
        r"\b(?:to|towards?|reach|at|until you (?:reach|see)) (?:the )?center\b", text
    ):
        return UNCLEAR
    return Grade(True, "direction", "地标顺序、分支方向和终点都对上了。")


def grade_direction(item, answer):
    facts = item.facts
    key = facts.get("card", item.target)
    if UNCERTAIN.search(answer.casefold()):
        return UNCLEAR
    text = " ".join(words(answer))
    if re.search(
        r"\b(?:don't know|no idea|not certain|not sure|didn't hear|can't remember|don't think)\b",
        text,
    ):
        return UNCLEAR
    text = re.sub(r"^(?:no (?=it|take|go)|(?:no )?not quite )", "", text)
    text = re.sub(r"\b(?:main gate|main entrance)\b", "gate", text)
    text = re.sub(r"\bcentral plaza\b", "plaza", text)
    text = re.sub(r"\bstudent cent(?:er|re)\b", "center", text)
    if key == "start":
        return _start(text)
    if key == "verify":
        meaning = rules(answer, {"scenarioId": facts["scenario"], "expressedFacts": []})
        if (
            not meaning.confirm
            or meaning.correct
            or not re.search(
                r"\b(?:bye|goodbye|welcome|luck|enjoy|see you|take care|great day|nice day|good day|safe trip|have fun)\b",
                text,
            )
        ):
            return Grade(
                None, "unresolved", "请先明确确认走法，再道别。这次不计入对错。"
            )
        text = re.sub(r"^(?:yes )?(?:(?:that's|that is) )?right\b", "", text)
    route = _expected(facts, key)
    if not route:
        return UNCLEAR
    text = _mark(text, facts, route)
    if key != "verify" and not re.search(r"<(?:route|other|stairs)>", text):
        return UNCLEAR
    # Consume only exclusions whose object is unambiguous. An unsupported
    # negative elsewhere in the answer must never become a positive choice.
    text = re.sub(
        r"\b(?:avoid|no|without) (?:the |any )?(?:steps?|stairs?)\b", "", text
    )
    text = re.sub(r"\b(?:isn't|not) (?:on |in )?(?:the )?<wrong>(?: path)?", "", text)
    if key in ("detour", "verify"):
        text = re.sub(r"<other> (?:is |has been )?(?:closed|blocked)\b", "", text)
        text = re.sub(
            r"\b"
            + AVOID
            + r" (?:take |go (?:via|through) |use )?(?:the )?(?:closed )?<(?:other|stairs)>",
            "",
            text,
        )
    text = " ".join(text.split())
    if key == "detour" and re.search(r"\b(?:avoid|skip|bypass) (?:the )?<route>", text):
        return Grade(
            False,
            "avoid_open",
            "你点对了开放路线，但说的是避开它。请直接推荐这条路线。",
        )
    if re.search(
        r"\b(?:has|with|includes?|involves?) (?:some |the )?(?:stairs?|steps?)\b(?! free)",
        text,
    ):
        return UNCLEAR
    if re.search(
        r"\b(?:closed|blocked|nowhere|away from|avoid|skip|bypass|instead of|rather than|unavailable)\b"
        r"|<wrong>|<other>|<stairs>",
        text,
    ) or NEGATIVE.search(text):
        return WRONG_ROUTE
    if key == "verify":
        return Grade(True, "confirmation", "你核实了走法，也友好地道了别。")
    if "<route>" not in text:
        return UNCLEAR
    if key == "detour":
        if re.fullmatch(r"(?:the )?<route>(?: instead)?", text) or re.search(
            r"\b"
            + TRAVEL
            + r" (?:the |via |through |along |to |<side> path (?:via |through )?){0,3}<route>"
            r"|<route> (?:route |path )?(?:is|remains) (?:still |the only )?(?:open|available|the alternative)\b",
            text,
        ):
            return Grade(True, "direction", "选对了仍然开放的无台阶路线。")
        return UNCLEAR
    if "<side>" not in text:
        return UNCLEAR
    if key in ("brief", "echo"):
        return _journey(text, key)
    via = re.search(r"\b(?:via|through|along) (?:the )?<route>", text)
    location = re.search(
        r"<route>(?: is|'s| it's| runs down)? (?:on |in |at )?(?:the )?<side>"
        r"|<side>(?: path| route| one)? (?:is |leads to |via |through )?(?:the )?<route>",
        text,
    )
    if via or (key != "via" and location):
        return Grade(True, "direction", "方向和路线名称相符。")
    return UNCLEAR
