"""Curated Unit 2 scaffolds and short, independently checkable retrieval tasks."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Card:
    prompt: str
    answer: str
    alternatives: tuple[str, ...] = ()

    def grade(self, text):
        value = " ".join(text.lower().strip(" \t\r\n.?!。？！").split())
        # A draft, a sentence or an unrelated comment is not an explicit gap answer.
        if self.answer.isdigit():
            if not re.fullmatch(r"[0-9]{1,4}", value):
                return None
            return int(value) == int(self.answer)
        if not re.fullmatch(r"[a-z]{1,20}( [a-z]{1,20})?", value):
            return None
        return value in (self.answer, *self.alternatives)


REVIEWS = {
    "destination.ask": (
        Card("询问目的地，填一个疑问词。___ are you going?", "where"),
        Card("想问新同学要去哪里。___ would you like to go?", "where"),
    ),
    "comparison.time": (
        Card(
            "两条路分别要 260 秒和 275 秒。A is ___ seconds faster than B. 填数字。",
            "15",
        ),
        Card(
            "A 用 5 分钟，B 用 4 分 40 秒。B is ___ seconds faster than A. 填数字。",
            "20",
        ),
    ),
    "comparison.distance": (
        Card("A 长 320 米，B 长 290 米。A is ___ meters longer than B. 填数字。", "30"),
        Card("A 长 270 米，B 长 325 米。B is ___ meters longer than A. 填数字。", "55"),
    ),
    "route.via": (
        Card("补全表示“经由”的三个字母单词。Go to the gate ___ Central Plaza.", "via"),
        Card(
            "补全表示“经由”的三个字母单词。Take the right path ___ Glass Hall.", "via"
        ),
    ),
    "route.point": (
        Card(
            "地图从左到右是平台、坡道、大厅。The ramp is in the ___. 填一个英文单词。",
            "middle",
            ("center", "centre"),
        ),
        Card(
            "地图从左到右是平台、坡道、大厅。Glass Hall is on the ___. 填一个英文单词。",
            "right",
        ),
    ),
    "route.detour": (
        Card(
            "只有 Market Ramp 和 Glass Hall 无台阶，坡道关闭了。Let's take ___ instead. 填路线全名。",
            "glass hall",
        ),
        Card(
            "只有 Market Ramp 和 Glass Hall 无台阶，大厅关闭了。Let's take ___ instead. 填路线全名。",
            "market ramp",
        ),
    ),
}


def choose(concept, previous_item):
    index = 1 if previous_item == f"review_{concept.replace('.', '_')}_0" else 0
    return f"review_{concept.replace('.', '_')}_{index}", REVIEWS[concept][index]


# Openers deliberately omit an answer's destination, quantities and route.
CLUES = {
    "meet": ("where", "Welcome! Where …"),
    "access": ("stairs", "Can you use …"),
    "priority": ("prefer", "Do you prefer …"),
    "recap": ("step-free", "You need a …"),
    "start": ("straight", "Go straight to …"),
    "stairs": ("stairs", "Library Terrace has …"),
    "options": ("both", "The two step-free paths are …"),
    "point": ("path", "Market Ramp is …"),
    "time": ("seconds", "… is … seconds faster than …"),
    "distance": ("meters", "… is … meters longer than …"),
    "choice": ("because", "I recommend … because …"),
    "repair": ("via", "Not quite. Take the …"),
    "switch": ("get to", "How can I get to …"),
    "follow": ("avoid", "I need to avoid …"),
    "details": ("how long", "How long does …"),
    "echo": ("via", "At Central Plaza, take …"),
    "detour": ("instead", "Let's take … instead."),
    "impact": ("longer / farther", "It's …"),
    "brief": ("via", "From the Main Gate, …"),
    "verify": ("right", "That's …"),
}


def hint(workshop, strategy):
    if strategy == "switch_text":
        return "没听清，可以切换到文字输入，刚才的识别不会计入成绩。"
    if strategy == "recall":
        return workshop["goal"]
    keyword, starter = CLUES[workshop["key"]]
    return (
        "试着用这个开头或句型  " + starter
        if strategy == "starter"
        else "试着用上  " + keyword
    )
