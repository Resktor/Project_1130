"""Bounded assertions about a pair of routes in a pinned campus map.

A comparison needs one identifiable subject, direction and measured difference.
Unsupported scope or ambiguity asks for clarification without recording a miss.
"""

import re

from ....speaking_language import NUMBERS, numeric
from .curriculum import TARGETS, Grade, norm

UNCLEAR = Grade(
    None,
    "unresolved",
    "我还不能确认这句话的意思。请说清路线和比较结果，这次不计入对错。",
)
UNCERTAIN = re.compile(
    r"[?？]|\b(?:maybe|perhaps|might|may|possibly|unsure|wonder|guess|think|not sure|or)\b"
    # Voice transcripts often omit question marks. Also exclude a retelling
    # of a previous trip as evidence for the instructions being requested now.
    r"|^\s*(?:is|are|can|could|would|should|will|do|does|did|was|were|which|what|where|how)\b"
    r"|\b(?:used to|yesterday|last (?:week|month|year|time)|walked|went|took)\b"
)
NEGATIVE = re.compile(r"\b(?:not|no|never|neither|nor|cannot)\b|n't\b")
QUANTITY = re.compile(
    r"\b(\d+)\s*(?:(?:fewer|more|less|extra|additional)\s+)?(seconds?|secs?|s|metres?|meters?|m)\b"
)


def grade_gap(facts, answer):
    """Parse one unsigned measurement, including spoken numbers under 100."""
    if facts.get("card") in ("time", "distance"):
        return grade_route(facts, answer)
    if UNCERTAIN.search(answer.casefold()):
        return Grade(
            None, "unresolved", "请确认差值和英文单位，再回答一次。这次不计入对错。"
        )
    text = norm(answer)
    unit = facts["unit"]
    expected = facts["gap"]
    if facts.get("practice_conditions"):
        values = [r[unit] for r in facts["routes"] if not r["stairs"]]
        if len(values) != 2 or abs(values[0] - values[1]) != expected:
            return UNCLEAR
    match = re.fullmatch(
        r"(\d+|[a-z]+(?:[- ][a-z]+)?)(?:\s+|(?<=\d))(seconds?|secs?|s|metres?|meters?|m)",
        text,
    )
    if not match:
        return Grade(None, "unresolved", "请只回答一个差值和英文单位。这次不计入对错。")
    amount, suffix = match.groups()
    if amount.isdecimal():
        value = amount.lstrip("0") or "0"
    else:
        parts = amount.replace("-", " ").split()
        first = NUMBERS.get(parts[0])
        last = NUMBERS.get(parts[-1])
        if first is None or (
            len(parts) == 2 and (first < 20 or last not in range(1, 10))
        ):
            return Grade(
                None, "unresolved", "我没能核对这个英文数字。可以改用数字和单位。"
            )
        value = str(first + (last if len(parts) == 2 else 0))
    if (unit == "seconds") != suffix.startswith("s"):
        return Grade(
            False,
            "wrong_unit",
            "数字后面的单位和比较对象不一致。" + TARGETS["units"].clue,
        )
    if value != str(expected):
        return Grade(False, "wrong_gap", "单位正确。再用较大的数减去较小的数。")
    return Grade(True, "quantity", "差值和单位都正确。")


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
            # Earlier supplementary snapshots contain the display name and
            # measurements but no route ID.
            found.add(route["name"])
    return found


def _comparison(facts, text):
    key = facts.get("card", "choice")
    choosing = key == "choice"
    # Older recommendation cards stored only the A/B scenario.
    time = key == "time" or (
        key in ("choice", "impact") and facts.get("scenario") == "B"
    )
    if choosing and "metric" in facts:
        time = facts["metric"] == "seconds"
    metric = "seconds" if time else "meters"
    routes = sorted(
        (r for r in facts["routes"] if not r["stairs"]), key=lambda r: r[metric]
    )
    if len(routes) != 2:
        return UNCLEAR
    small, large = routes
    # The subject of a comparison need not be the recommended route.
    if choosing:
        choices = re.split(
            r"\b(?:recommend|suggest|choose|pick|prefer|go with|opt for|my choice is|my recommendation is|take)\s+",
            text,
        )
        if len(choices) > 2:
            return UNCLEAR
        if len(choices) == 2:
            before, after = choices
            selected = re.split(
                r"[.,;!]|\b(?:because|since|as|for|over|instead of|which)\b", after
            )[0]
            names = _names(selected, routes)
            if len(names) != 1 or NEGATIVE.search(text):
                return UNCLEAR
            if small["name"] not in names:
                return Grade(
                    False,
                    "comparison",
                    "最后推荐的路线不符合新生的偏好。" + TARGETS["comparison"].clue,
                )
            if _names(before, routes):
                text = before
    # "Not as slow as" is a strict comparison. "Not faster" could also mean a tie.
    text = re.sub(r"(?:is not|isn't) as slow as\b", "is faster than", text)
    text = re.sub(r"(?:is not|isn't) as fast as\b", "is slower than", text)
    # Check repeated assertions separately. Never attribute the second
    # predicate to the first subject just because the two verbs agree.
    clauses = re.split(r"[.!;,]|\b(?:but|actually|however|yet|whereas|and)\b", text)
    for clause in clauses[1:]:
        names = _names(clause, routes)
        if not names:
            continue
        if len(names) != 1 or NEGATIVE.search(clause):
            return UNCLEAR
        more = r"slower|longer" if time else r"farther|further|longer"
        less = r"faster|quicker" if time else r"shorter|closer"
        up = bool(re.search(r"\b(?:" + more + r")\b", clause))
        down = bool(re.search(r"\b(?:" + less + r")\b", clause))
        if up == down:
            return UNCLEAR
        if up != (large["name"] in names):
            return Grade(False, "direction", "后一句的比较方向与路线表不符，请再核对。")
    amount = QUANTITY.search(text)
    numbers = re.findall(r"\d+", text)
    # A recommendation need not repeat a number. If supplied, the number
    # must be true. Do not endorse a second unverified accessibility claim.
    if (
        (not amount and (not choosing or numbers))
        or len(numbers) > 1
        or NEGATIVE.search(text)
        or re.search(r"\b(?:avoid|skip|bypass|closed|blocked)\b", text)
        or re.search(r"\b(?:steps?|stairs?)\b(?! free)", text)
    ):
        return UNCLEAR
    if amount and time != amount[2].startswith("s"):
        return Grade(False, "wrong_unit", TARGETS["units"].clue)

    parts = re.split(r"\b(?:than|instead of|compared (?:with|to)|versus|vs)\b", text)
    if len(parts) > 2:
        return UNCLEAR
    subject = _names(parts[0], facts["routes"])
    if key == "impact" and not subject and len(parts) == 1:
        # The previous turn explicitly names the open alternative.
        subject = {large["name"]}
    options = {small["name"], large["name"]}
    if len(subject) != 1 or not subject <= options:
        return UNCLEAR
    if len(parts) == 2 and _names(parts[1], facts["routes"]) != options - subject:
        return UNCLEAR

    if choosing:
        quick = re.search(
            r"\b(?:fast(?:er|est)?|quick(?:er|est)?|less time|saves? time|sooner)\b",
            text,
        )
        short = re.search(
            r"\b(?:short(?:er|est)?|less walking|walk less|less distance|closer)\b",
            text,
        )
        if bool(quick) == bool(short) or re.search(
            r"\b(?:longer|slower|farther|further|more|extra)\b", text
        ):
            return UNCLEAR
        if time != bool(quick) or small["name"] not in subject:
            return Grade(
                False, "comparison", "先核对对方的偏好。" + TARGETS["comparison"].clue
            )
        if not amount:
            return Grade(
                True, "comparison_checked", "推荐的路线和理由都符合对方的要求。"
            )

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
    if greater != (large["name"] in subject):
        return Grade(
            False,
            "direction",
            "再看哪条路线用时更长。" if time else "再看哪条路线的距离更远。",
        )
    if int(amount[1]) != large[metric] - small[metric]:
        return Grade(False, "wrong_gap", "单位正确。再用较大的数减去较小的数。")
    return Grade(True, "comparison_checked", "路线、比较方向和差值都正确。")


def _stairs(clause):
    """Return whether a clause asserts the presence of stairs, or None."""
    neither = "neither " in clause and " nor " in clause
    if neither:
        clause = (
            clause.replace("neither ", "")
            .replace(" nor ", " and ")
            .replace(" any ", " ")
        )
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
    expected = {r["name"]: r["stairs"] for r in routes}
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
    if any(stairs != bool(expected[k]) for k, stairs in claims.items()):
        return Grade(
            False, "access", "请核对本题路线表的台阶列，再说哪些路线可以避开台阶。"
        )
    if not required <= claims.keys():
        return UNCLEAR
    if (facts["card"] == "options" or facts.get("practice_conditions")) and any(
        not re.search(r"\b" + re.escape(name.casefold()) + r"\b", text)
        for name in required
    ):
        return Grade(
            None,
            "unresolved",
            "通行条件说对了，请再用表中的路线全名回答。这次不计入对错。",
        )
    return Grade(True, "verified", "路线的通行条件与本题数据相符。")


def _recap(facts, text):
    """Check the three parts of the student's request, including their priority."""
    if not re.search(r"\bstudent cent(?:er|re)\b", text):
        return UNCLEAR
    if re.search(r"\bfrom (?:the )?student cent(?:er|re)\b", text):
        return Grade(False, "direction", "学生中心是目的地。请再说一遍要去哪里。")
    stairs = _stairs(text)
    speed = re.search(
        r"\b(?:fast(?:er|est)?|quick(?:er|est)?|sooner|less time|save time|hurry|late)\b",
        text,
    )
    distance = re.search(
        r"\b(?:short(?:er|est)?|less walking|walk less|less distance|closer)\b", text
    )
    if stairs is None or bool(speed) == bool(distance):
        return UNCLEAR
    metric = facts.get("metric", "seconds" if facts["scenario"] == "B" else "meters")
    if stairs or (metric == "seconds") != bool(speed):
        return Grade(
            False, "preference", "请再核对新生是否方便走台阶，以及更看重用时还是距离。"
        )
    return Grade(True, "recap", "目的地、无台阶需求和选路偏好都说对了。")


def grade_route(facts, answer):
    if re.search(r"\b(?:minus|negative)\b|[-−]\s*\d", answer.casefold()):
        return UNCLEAR
    # numeric() adds adjacent number words, including malformed phrases
    # such as "thirty ten". Only accept a tens word followed by a unit.
    word = "|".join(NUMBERS)
    for pair in re.finditer(rf"\b({word})[ -]+({word})\b", answer.casefold()):
        if NUMBERS[pair[1]] < 20 or NUMBERS[pair[2]] not in range(1, 10):
            return UNCLEAR
    text = numeric(" ".join(answer.casefold().replace("’", "'").split())).replace(
        "-", " "
    )
    if UNCERTAIN.search(text):
        return UNCLEAR
    if facts.get("card") == "recap":
        return _recap(facts, text)
    if facts.get("card") in ("stairs", "options"):
        return _accessibility(facts, text)
    return _comparison(facts, text)
