"""Oral transfer must elicit the skill that was missed, on the same rubric."""

from .mandatory import exchange
from .materials import select

# Hypothetical branches only appear in labelled practice tables. Nothing
# changes the original map, recorded lines or the active textbook scenario.
BRANCHES = {
    "A": ("Pine Walk", "Lake Path", "Music Hall"),
    "B": ("Garden Lane", "Science Court", "Art Bridge"),
}


def _table(task, key, scenario):
    rows = task.facts["routes"]
    task.facts["practice_conditions"] = True
    task.source += " · 新设练习数据"
    for row, name in zip(rows, BRANCHES[scenario], strict=True):
        task.example = task.example.replace(row["name"], name)
        row["name"] = name

    if key in ("stairs", "options"):
        # Move the obstruction too. Repeating the original sides or route
        # names cannot answer this exercise.
        obstruction = "middle" if scenario == "A" else "right"
        for row in rows:
            row["stairs"] = row["side"] == obstruction
        (blocked,) = (r["name"] for r in rows if r["stairs"])
        first, second = (r["name"] for r in rows if not r["stairs"])
        if key == "stairs":
            task.passage = "I have a rolling bag. Which path should I avoid, and why?"
            task.question = "用本题表格中的路线全名说明哪条路有台阶。"
            task.example = f"{blocked} has stairs."
        else:
            task.passage = (
                "I can't climb steps with this cart. What are my two options?"
            )
            task.question = "根据新表格，说出两条可走的路线全名和共同特点。"
            task.example = f"{first} and {second} are both step-free."
        task.hint = "只看这张表的台阶列，再用完整路线名说明通行条件。"
        return

    routes = sorted(
        (r for r in rows if not r["stairs"]), key=lambda r: r[task.facts["metric"]]
    )
    preferred, alternative = (r["name"] for r in routes)
    task.passage = {
        "repair": f"So I turn left to take {preferred}, right?",
        "echo": f"I'm at Central Plaza. Repeat the directions via {preferred} to the Student Center, please.",
        "brief": f"{preferred} is closed. Guide me from the Main Gate to the Student Center via {alternative}.",
    }[key]


def generate(book, plan, options, recent):
    key = plan.point
    variant, scenario = select({f"transfer:{key}:{s}": s for s in BRANCHES}, recent)
    card = next(c for c in book["cards"][scenario] if c["key"] == key)
    task = exchange(book, card, scenario, options)
    task.item = variant
    if key == "point":
        # Use the actual campus map for a pointing exercise.
        target = "H" if scenario == "A" else "T"
        route = next(r for r in task.facts["routes"] if r["id"] == target)
        task.facts["point"] = target
        task.passage = f"Can you show me {route['name']}? Which side is it on?"
        task.question = "点选刚才提到的路线，再用英语说出路线名称和位置。"
        task.example = f"{route['name']} is the {route['side']} path."
    elif key == "follow":
        task.passage = {
            "A": "You're pushing a cart full of books. What kind of path should I find for you?",
            "B": "Your ankle hurts today. What do you need to know before we choose a route?",
        }[scenario]
    elif key == "recap":
        task.passage = {
            "A": "I'm going to the Student Center. I can't climb stairs and I'd like to walk less. Can you check my plan?",
            "B": "I'm late for class at the Student Center. I can't use the stairs. What do I need?",
        }[scenario]
    else:
        _table(task, key, scenario)
    return task
