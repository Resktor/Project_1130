"""Generate hypothetical, self-contained data for a pair of accessible routes."""

from .curriculum import TARGETS, Exercise
from .materials import INTERESTS, select


def _metric(book, source):
    # Follow the actual error through retry, change and next-session review.
    if source in {"campus_time", "gap_seconds"}:
        return "seconds"
    if source in {"campus_distance", "gap_meters"}:
        return "meters"
    if source.startswith("practice:"):
        return source.split(":")[2]
    for key, scene in book["scenarios"].items():
        if source in (f"campus_{key}_choice", f"campus_{key}_impact"):
            return scene["preference"]
    return None


def _rows(book, metric, level, interest, index):
    from .mandatory import route_rows

    # Build fresh rows before modifying any value. Keep the names, stairs,
    # direction and connectivity. The real campus map is never rewritten.
    rows = route_rows(book)
    pair = [row for row in rows if not row["stairs"]]
    if len(pair) != 2:
        raise ValueError("a unique pair of accessible routes is required")
    seed = tuple(INTERESTS).index(interest) * 4 + index
    # Easier tasks use multiples of five. Follow-up tests require subtraction
    # with less regular numbers and sometimes reverse the winning route.
    if level == "easy":
        distances = (25, 30, 35, 45, 50, 55, 60, 65)
        times = (5, 15, 20, 25, 30, 35)
    else:
        distances = tuple(range(31, 63, 2))
        times = tuple(range(9, 29, 2))
    offset = 1 + seed + (16 if metric == "meters" else 0)
    shorter = (seed + (metric == "meters")) % 2
    for key, gaps, winner in (
        ("meters", distances, shorter),
        ("seconds", times, 1 - shorter),
    ):
        low, high = sorted(row[key] for row in pair)
        choices = [g for g in gaps if g != high - low]
        gap = choices[seed % len(choices)]
        base = low + (5 if level == "easy" else 3) * (offset % 13 + 1)
        pair[winner][key] = base
        pair[1 - winner][key] = base + gap
    return rows


def generate(book, plan, options, recent):
    interest = options["interest"]
    requested = {"time": "seconds", "distance": "meters"}.get(plan.point) or _metric(
        book, plan.source_item
    )
    candidates = {}
    for scene in book["scenarios"].values():
        metric = scene["preference"]
        if metric not in ("seconds", "meters") or (requested and requested != metric):
            continue
        for index in range(4):
            rows = _rows(book, metric, plan.level, interest, index)
            a, b = sorted(
                (r for r in rows if not r["stairs"]), key=lambda row: row[metric]
            )
            # The same comparison is the same test even if the framing changes.
            item = f"practice:{plan.target}:{metric}:{a['id']}:{a[metric]}:{b[metric]}"
            candidates[item] = scene, rows, a, b
    item, (scene, rows, a, b) = select(candidates, recent)
    metric = scene["preference"]
    timed = metric == "seconds"
    facts = {"routes": rows, "practice_conditions": True}
    if plan.target == "units":
        gap = b[metric] - a[metric]
        label = "time" if timed else "distance"
        # Fixed question order cannot reveal which route has the smaller value.
        first, second = sorted((a["name"], b["name"]))
        line = f"What is the difference in {label} between {first} and {second}?"
        question = "根据表中数据，算出两条路线的差值。"
        instruction = "只需回答数字和英文单位。"
        answer = f"{gap} {metric}"
        facts.update(gap=gap, unit=metric)
        if plan.issue == "direction":
            word = "slower" if timed else "farther"
            line = f"Compare the {label} for {first} and {second}. Which is {word}, and by how much?"
            question = (
                "根据表中数据，说清哪条路线"
                + ("更慢" if timed else "更远")
                + "以及相差多少。"
            )
            instruction = "请用英文说出路线名称、比较方向、差值和单位。"
            answer = f"{b['name']} is {gap} {metric} {word} than {a['name']}."
            facts.update(card=label)
    else:
        word = "faster" if timed else "shorter"
        line = scene["need"] + " Which step-free route should I take?"
        question = "根据表中数据，推荐一条符合新生要求的无台阶路线。"
        instruction = "先说路线全名，再用英文比较级解释。"
        answer = f"{a['name']} is {word} than {b['name']}."
        facts.update(name=a["name"], other=b["name"], metric=metric)
    hint = TARGETS[plan.target].clue
    if plan.issue == "wrong_gap":
        hint = "先选对列，再把这一列的大数减去小数。两行的先后顺序不影响结果。"
    elif plan.issue == "wrong_unit":
        hint = "先圈出问题中的比较对象。time 比的是时间，distance 比的是距离。" + hint
    return Exercise(
        item=item,
        target=plan.target,
        source=book["code"] + " · 校园问路 · 新设练习数据",
        passage=f"I'm here for {INTERESTS[interest][1]}. " + line,
        question=question,
        instruction=instruction,
        example=answer,
        hint=hint,
        facts=facts,
    )
