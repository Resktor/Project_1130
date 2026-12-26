"""Keep a textbook cluster for provenance and an assessable objective for review.

Only stable, authored item IDs establish equivalence. Neither a student's answer
nor a model's wording is a learning key. Other courses use their own target IDs.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Point:
    group: str
    label: str
    items: tuple[str, ...]


VOCAB = "kp_club_vocab"
SCHEDULE = "kp_time_place"
DETAIL = "kp_listening_detail"
AURAL = frozenset(
    {"story", "equipment", "subject", "notebook", "tablet", "headphones", "travel"}
)
POINTS = {
    "story": Point(VOCAB, "听辨故事主题", ("ov-q1",)),
    "equipment": Point(VOCAB, "听辨随身物品", ("ov-q2", "u1-l1-s8_headphones")),
    "confidence": Point(VOCAB, "形容词辨义", ("voc-q1", "u1-l2-s5_confident")),
    "past": Point(VOCAB, "prepare 的过去式", ("voc-q2", "u1-l1-s6_prepared")),
    "order": Point(SCHEDULE, "活动先后顺序", ("wu-q1", "wu-q2")),
    "room": Point(SCHEDULE, "活动教室定位", ("lis-q1", "u1-l1-s4_Room_204")),
    "meeting": Point(
        SCHEDULE,
        "集合与开始时间",
        ("lis-q2", "u1-l1-s9_four_fifteen", "u1-l1-s4_four_thirty"),
    ),
    "subject": Point(DETAIL, "听写学科名称", ("lis-q3", "u1-l1-s10_math_class")),
    # Other terms used by the old random gap generator. A correct response
    # here must never substitute for an independent test of a different term.
    "gather": Point(VOCAB, "动词辨义 · 集合", ("u1-l2-s1_gather",)),
    "dialogue": Point(VOCAB, "名词辨义 · 对话", ("u1-l1-s5_dialogue",)),
    "exciting": Point(VOCAB, "形容词辨义 · 事物感受", ("u1-l1-s7_exciting",)),
    "floor": Point(SCHEDULE, "楼层定位", ("u1-l1-s4_second_floor",)),
    "gate": Point(SCHEDULE, "集合地点", ("u1-l1-s9_library_gate",)),
    "notebook": Point(DETAIL, "听写物品 · 笔记本", ("u1-l1-s7_notebook",)),
    "tablet": Point(DETAIL, "听写物品 · 平板电脑", ("u1-l1-s7_tablet",)),
    "headphones": Point(DETAIL, "听写物品 · 耳机", ("u1-l1-s8_headphones",)),
    "travel": Point(DETAIL, "听写故事主题", ("u1-l1-s6_space_travel",)),
}

# The planner sees a syllabus key. The ledger sees the stable ID of the
# particular card that was shown, including its scenario where applicable.
ORAL = {
    "time": Point(
        "units",
        "时间差与快慢",
        ("time", "campus_time", "campus_B_impact", "gap_seconds"),
    ),
    "distance": Point(
        "units",
        "距离差与远近",
        ("distance", "campus_distance", "campus_A_impact", "gap_meters"),
    ),
    "access": Point(
        "access", "询问能否走台阶", ("access", "campus_access", "access_a", "access_b")
    ),
    "stairs": Point("access", "说明哪条路有台阶", ("stairs", "campus_stairs")),
    "options": Point("access", "列出无台阶路线", ("options", "campus_options")),
    "follow": Point("access", "说明无障碍需求并问路", ("follow", "campus_follow")),
    "priority": Point(
        "preference",
        "询问路线偏好",
        ("priority", "campus_priority", "priority_a", "priority_b"),
    ),
    "recap": Point(
        "preference", "复述出行需求", ("recap", "campus_A_recap", "campus_B_recap")
    ),
    "point": Point("via", "指图说明路线位置", ("point", "campus_point")),
    "repair": Point(
        "via", "纠正分支方向", ("repair", "campus_A_repair", "campus_B_repair")
    ),
    "echo": Point(
        "via", "复述广场到终点的走法", ("echo", "campus_A_echo", "campus_B_echo")
    ),
    "brief": Point(
        "via", "从校门完整带路", ("brief", "campus_A_brief", "campus_B_brief")
    ),
    # Older generic via practice only checked a branch and a preposition.
    "branch": Point("via", "说出方向和途经路线", ("via_R", "via_H")),
}
OBJECTIVES = {**POINTS, **ORAL}
INDEX = {(p.group, item): key for key, p in OBJECTIVES.items() for item in p.items}
GROUPS = frozenset(p.group for p in OBJECTIVES.values())


def grouped(group, track=None):
    if track is None:
        return group in GROUPS
    if track == "speaking":
        return any(p.group == group for p in ORAL.values())
    return track == "listening" and group in {VOCAB, SCHEDULE, DETAIL}


def identify(group, item, track=None):
    if not grouped(group, track):
        return ""
    if group == "units" and item.startswith("practice:units:"):
        return {"seconds": "time", "meters": "distance"}.get(item.split(":")[2], "")
    if item.startswith("transfer:"):
        key = item.split(":", 2)[1]
        if key in OBJECTIVES and OBJECTIVES[key].group == group:
            return key
    return INDEX.get((group, item), "")


def label(targets, group, item, track=None):
    key = identify(group, item, track)
    if key:
        return OBJECTIVES[key].label
    return targets[group].label if group in targets else group


def get(progress, group, key=""):
    state = progress.get("targets", {}).get(group, {})
    return state.get("points", {}).get(key, {}) if key else state


def for_item(progress, item):
    group = item["target"]
    return get(progress, group, identify(group, item["item"], progress.get("track")))


def display(progress, targets):
    """Yield the specific objectives once. Group totals are never extra grades."""
    for group, state in progress.get("targets", {}).items():
        if group not in targets:
            continue
        if "points" not in state:
            yield targets[group].label, state
            continue
        for key, point in state["points"].items():
            if key in OBJECTIVES:
                yield OBJECTIVES[key].label, point
            else:
                yield targets[group].label + "（旧记录待复核）", point


def task_label(snap):
    """Do not expose the lemma or form from the review label during a test."""
    exercise = snap["exercise"]
    if not snap["graded"]:
        point = identify(exercise["target"], exercise["item"], snap.get("track"))
        if point == "past":
            return "动词形式"
        if point in {"notebook", "tablet", "headphones"}:
            return "听写物品"
    return snap["target"]


def hide_clue(view, snap):
    """Use the neutral heading in the active task, sidebar and earlier rounds."""
    name = task_label(snap)
    if name == snap["target"]:
        return
    previous = snap["target"]
    view["target"] = name
    learning = dict(view["learning"])
    for key in ("priorities", "mastered", "due"):
        learning[key] = [name if v == previous else v for v in learning.get(key, [])]
    learning["upcoming"] = [
        {**row, "label": name} if row["label"] == previous else row
        for row in learning.get("upcoming", [])
    ]
    view["learning"] = learning
    for row in view["rounds"]:
        if row["label"] == previous or row["label"].startswith(previous + "（"):
            row["label"] = name + row["label"][len(previous) :]
