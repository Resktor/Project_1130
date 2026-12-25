"""Bounded assertions about a pair of routes in a pinned campus map.

A comparison needs one identifiable subject, direction and measured difference.
Unsupported scope or ambiguity asks for clarification without recording a miss.
"""

import re

from ....speaking_language import numeric
from .curriculum import TARGETS, Grade

UNCLEAR = Grade(
    None,
    "unresolved",
    "我还不能确认这句话的意思。请说清路线和比较结果，这次不计入对错。",
)
UNCERTAIN = re.compile(
    r"[?？]|\b(?:maybe|perhaps|might|may|possibly|unsure|wonder|guess|think|not sure|or)\b"
)
NEGATIVE = re.compile(r"\b(?:not|no|never|neither|nor|cannot)\b|n't\b")
QUANTITY = re.compile(
    r"\b(\d+)\s*(?:(?:fewer|more|less|extra|additional)\s+)?(seconds?|secs?|s|metres?|meters?|m)\b"
)


def _names(text, routes):
    """Prefer full names and only accept unambiguous aliases from the map."""
    found = set()
    for route in routes:
        name = route["name"].casefold()
        aliases = [name, route["side"] + " path"]
        if name == "glass hall":
            aliases.append("glass corridor")
        if name == "market ramp":
            aliases.append("ramp")
        if any(re.search(r"\b" + re.escape(a) + r"\b", text) for a in aliases):
            found.add(route["id"])
    return found


def _comparison(facts, text):
    key = facts["card"]
    time = key == "time" or (key == "impact" and facts["scenario"] == "B")
    metric = "seconds" if time else "meters"
    routes = sorted(
        (r for r in facts["routes"] if not r["stairs"]), key=lambda r: r[metric]
    )
    if len(routes) != 2:
        return UNCLEAR
    small, large = routes
    # "Not as slow as" is a strict comparison. "Not faster" could also mean a tie.
    text = re.sub(r"(?:is not|isn't) as slow as\b", "is faster than", text)
    text = re.sub(r"(?:is not|isn't) as fast as\b", "is slower than", text)
    amount = QUANTITY.search(text)
    if not amount or len(re.findall(r"\d+", text)) != 1 or NEGATIVE.search(text):
        return UNCLEAR
    if time != amount[2].startswith("s"):
        return Grade(False, "wrong_unit", TARGETS["units"].clue)

    parts = re.split(r"\b(?:than|instead of|compared (?:with|to)|versus|vs)\b", text)
    if len(parts) > 2:
        return UNCLEAR
    subject = _names(parts[0], facts["routes"])
    if key == "impact" and not subject and len(parts) == 1:
        # The previous turn explicitly names the open alternative.
        subject = {large["id"]}
    if len(subject) != 1 or not subject <= {small["id"], large["id"]}:
        return UNCLEAR
    if (
        len(parts) == 2
        and _names(parts[1], facts["routes"]) != {small["id"], large["id"]} - subject
    ):
        return UNCLEAR

    increase = r"longer|more|extra|additional|" + (
        "slower|later" if time else "farther|further"
    )
    decrease = r"less|fewer|saves?|" + (
        "faster|quicker|sooner|earlier|speedier" if time else "shorter|closer"
    )
    greater = bool(re.search(r"\b(?:" + increase + r")\b", text))
    smaller = bool(re.search(r"\b(?:" + decrease + r")\b", text))
    if greater == smaller:
        return UNCLEAR
    if greater != (large["id"] in subject):
        return Grade(
            False,
            "direction",
            "再看哪条路线用时更长。" if time else "再看哪条路线的距离更远。",
        )
    if int(amount[1]) != large[metric] - small[metric]:
        return Grade(False, "wrong_gap", "单位正确。再用较大的数减去较小的数。")
    return Grade(True, "verified", "路线、比较方向和差值都正确。")


def _stairs(clause):
    """Return whether a clause asserts the presence of stairs, or None."""
    neither = "neither " in clause and " nor " in clause
    if neither:
        clause = clause.replace("neither ", "").replace(" nor ", " and ")
    # Strip the single supported predicate. Any remaining negation may have
    # wider scope, so it must not be treated as a positive assertion.
    predicate = re.compile(
        r"\b(?P<blocked>(?:not|isn't|aren't) (?:step free|stair free|accessible))\b"
        r"|\b(?P<free>(?:step free|stair free|accessible)|"
        r"(?:0|no|without|avoid|(?:does not|do not|doesn't|don't) (?:have|include|involve|require)) "
        r"(?:(?:any|the) )?(?:steps?|stairs?))\b"
        r"|\b(?P<stairs>(?:has|have|includes?|involves?|requires?|there are|there is|with|climb|take) "
        r"(?:(?:some|many|a flight of|the|[1-9]\d*) )?(?:steps?|stairs?))\b"
    )
    matches = list(predicate.finditer(clause))
    if len(matches) != 1 or NEGATIVE.search(predicate.sub("", clause)):
        return None
    return (matches[0].lastgroup != "free") != neither


def _accessibility(facts, text):
    routes = facts["routes"]
    expected = {r["id"]: r["stairs"] for r in routes}
    required = {
        k
        for k, stairs in expected.items()
        if bool(stairs) == (facts["card"] == "stairs")
    }
    claims = {}
    text = re.sub(r"^no[,!]\s*", "", text)
    # Keep coordinated names together, split only after a predicate.
    text = re.sub(r"\b(stairs?|steps?|free|accessible) and\b", r"\1.", text)
    for clause in re.split(r"[.!;]|\b(?:but|whereas|while)\b", text):
        names = _names(clause, routes)
        if not names:
            if re.search(r"\b(?:stairs?|steps?|accessible)\b", clause):
                return UNCLEAR
            continue
        stairs = _stairs(clause)
        if stairs is None or names.intersection(claims):
            return UNCLEAR
        claims.update(dict.fromkeys(names, stairs))
    if not required <= claims.keys():
        return UNCLEAR
    if any(stairs != bool(expected[k]) for k, stairs in claims.items()):
        return Grade(
            False, "access", "请核对地图上的台阶标记，再说哪些路线可以避开台阶。"
        )
    return Grade(True, "verified", "路线的通行条件与地图相符。")


def grade_route(facts, answer):
    text = numeric(" ".join(answer.casefold().replace("’", "'").split())).replace(
        "-", " "
    )
    if UNCERTAIN.search(text):
        return UNCLEAR
    if facts["card"] in ("stairs", "options"):
        return _accessibility(facts, text)
    return _comparison(facts, text)
