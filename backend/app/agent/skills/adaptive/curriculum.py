"""Local grading uses textbook facts and observable features, never the model's opinion."""

import re
from dataclasses import dataclass

from pydantic import Field

from ...protocol import Strict

LEVELS = ("easy", "normal", "hard")


@dataclass(frozen=True)
class Target:
    label: str
    clue: str
    pattern: str = ""


TARGETS = {
    "kp_content_stress": Target(
        "实词重读", "找出句中的动作、名词和具体时间。介词通常轻读。"
    ),
    "access": Target(
        "无障碍需求", "留意行李或台阶的线索。step-free 表示通行时无需走台阶。"
    ),
    "preference": Target(
        "确认路线偏好", "先问对方更在意路程还是时间，再核对是否需要避开台阶。"
    ),
    "start": Target("起点与地标", "从校门出发，先说直行，再说第一个地标。"),
    "ask_route": Target("向导问路", "用 How can I get to ...? 询问到达某地的路线。"),
    "details": Target("追问时间和距离", "How long 询问用时，How far 询问距离。"),
    "verify": Target("核实路线与道别", "先清楚确认，再加一句礼貌的祝福或告别。"),
    "writing_evidence": Target(
        "生活素材", "先写群聊或见面的具体事件，再写交流发生的变化。"
    ),
    "writing_opening": Target("搭建开头", "介绍社交媒体的常见用途，立场留给中心句。"),
    "writing_model": Target("拆解范例", "区分谁做了什么，以及为什么这件事会影响交往。"),
    "writing_point": Target("提出论点", "选一项具体的变化，说明对朋友关系的影响。"),
    "writing_solo": Target("独立成段", "依次写清观点、具体例子和原因，至少三句。"),
    "writing_identify": Target(
        "分析段落", "观点概括影响，例证描述一件事，解释连接事件与观点。"
    ),
    "writing_revise": Target(
        "修订全文", "按开头、两个主体段和结尾整理全文，用空行分段。核对题目字数。"
    ),
    "kp_time_place": Target("时间与地点", "先听表示时间和地点的介词，再辨认后面的词。"),
    "kp_club_vocab": Target("社团词汇", "留意这个词在句中描述的人、物或动作。"),
    "kp_chunks_invite": Target("邀请与约定", "注意提出邀请、询问或提醒时使用的词组。"),
    "kp_listening_detail": Target("精听细节", "再听一遍，找出表示具体事物的词。"),
    "destination": Target("询问目的地", "询问地点用 where，询问时间才用 when。"),
    "via": Target("路线与方向", "先确定分支的位置，再用 via 或 through 连接地标。"),
    "comparison": Target("比较路线", "用 faster 表示用时更短，shorter 表示路程更短。"),
    "units": Target(
        "时间与距离单位", "时间使用 seconds，距离使用 meters。先看比较的是什么。"
    ),
    "detour": Target("临时改道", "排除有台阶和已经封闭的路线，再建议另一条路线。"),
    "writing_scope": Target("审题与范围", "关注题目中的对象、主题和讨论范围。"),
    "writing_opinion": Target(
        "表达立场",
        "可以用 I think、I believe 或 In my view 引出观点。",
        r"\b(?:i (?:think|believe|feel|argue|agree|disagree|would argue)|in my (?:view|opinion)|from my perspective|to me)\b",
    ),
    "writing_example": Target(
        "举例支持",
        "用 For example、For instance 或 such as 补充具体实例。",
        r"\b(?:for example|for instance|such as|to illustrate|one example)\b",
    ),
    "writing_explain": Target(
        "解释原因",
        "用 because 或 since 解释观点和经历之间的联系。",
        r"\b(?:because|since|as a result of|due to|for the reason that)\b",
    ),
    "writing_ending": Target(
        "总结观点",
        "用 Overall、In conclusion 或 To sum up 概括你的立场。",
        r"\b(?:in conclusion|overall|to sum up|in short|in summary|all in all|on balance)\b",
    ),
}


class Exercise(Strict):
    item: str
    target: str
    source: str
    passage: str
    question: str
    instruction: str
    example: str
    hint: str
    anchor: str = ""
    response: str = "text"
    choices: list[dict] = Field(default_factory=list)
    fields: list[str] = Field(default_factory=list)
    pointing: bool = False
    facts: dict = Field(default_factory=dict)
    audio: dict | None = None
    origin: str = "textbook"
    notice: str = ""

    def public(self):
        return self.model_dump(exclude={"facts", "example", "hint", "item", "anchor"})

    def shows_answer_clue(self):
        """Also recognise in-progress practice saved before clues moved behind Help."""
        target = TARGETS.get(self.target)
        return bool(
            self.facts.get("answer_clue")
            or (self.hint and self.hint in self.instruction)
            or (target and target.clue and target.clue in self.instruction)
            or (self.audio and "首字母是" in self.question)
            or (self.target == "via" and "via、through" in self.question)
            or (
                self.anchor
                and target
                and target.pattern
                and re.search(
                    target.pattern, f"{self.question} {self.passage}".casefold()
                )
            )
        )


def words(value):
    return re.findall(r"[a-z]+(?:'[a-z]+)?", value.lower().replace("’", "'"))


def norm(value):
    return " ".join(
        value.casefold().strip(" \t\n.,?!。？！").replace("：", ":").split()
    )


def contains(text, value):
    return bool(
        re.search(
            r"(?<![a-z0-9])" + re.escape(norm(value)) + r"(?![a-z0-9])", norm(text)
        )
    )


def minimum(level):
    return (7, 11, 16)[LEVELS.index(level)]


@dataclass(frozen=True)
class Grade:
    # None is a request for clarification, never a failed attempt.
    passed: bool | None
    issue: str
    feedback: str


def grade_destination(answer):
    text = " ".join(words(answer))
    text = re.sub(r"\byou're\b", "you are", text)
    text = re.sub(r"\byou'd\b", "you would", text)
    if contains(text, "when") and not re.search(
        r"\b(?:where|destination|which|what place)\b", text
    ):
        return Grade(
            False,
            "where_when",
            "你问到了时间。现在要知道对方想去哪里，换一个疑问词试试。",
        )
    if re.search(
        r"\b(?:where (?:can|should|may|do|would|could|am) i (?!take you|lead you|bring you|direct you|guide you)|my destination|where is my|where (?:are|do) they)\b",
        text,
    ):
        return Grade(
            False,
            "wrong_person",
            "现在是你接待新生，请问对方想去哪里，用 you 或 your 指向对方。",
        )
    # Check the addressee, question focus and travel intent together. Looking
    # for an object, or asking where someone came from, is not a destination.
    request = re.search(
        r"\b(?:where (?:are |do |would |will |can |could |did |might )?you "
        r"(?:(?:are|would|want|trying|need|like|hoping|plan|planning|going|wish|to|have|heading|please|now|on|your|way|me) ){0,6}"
        r"(?:go|going|head|headed|heading|visit|reach|bound|get to|travel|end up|take you|show you|direct you|way to)"
        r"|where (?:can|should|may|could|shall) i (?:take|lead|bring|direct|guide) you"
        r"|(?:what|which|where)(?:'s| is| would be)? your (?:next |final |intended )?destination"
        r"|(?:what|which) (?:[a-z]+ ){0,3}(?:building|place|destination|location|department|room|office|hall|part of campus) "
        r"(?:[a-z']+ ){0,3}you (?:[a-z']+ ){0,6}(?:looking for|go|going|visit|reach|find|headed|heading|get to|directions to|bound for)"
        r"|(?:tell|give|show) me your destination|where to)\b",
        text,
    )
    if request and not re.search(
        r"\b(?:from|not|never|don't|didn't|came|yesterday|last night|last week)\b"
        r"|\b(?:going|go) to (?:eat|study|sleep|buy|do|meet)\b"
        r"|\b(?:for (?:breakfast|lunch|dinner)|on vacation|usually|every day)\b",
        text,
    ):
        return Grade(True, "destination", "问到了新生想去的地方。")
    return Grade(
        None,
        "unresolved",
        "我还不能确认你是在问新生的目的地。请换一种说法，或先问我。这次不计入对错。",
    )


def _speaking(item, answer):
    text = norm(answer)
    key = item.target
    facts = item.facts
    if key == "destination":
        return grade_destination(answer)
    elif key == "units":
        unit = facts["unit"]
        match = re.fullmatch(
            r"(\d+|ten|forty)\s*(seconds?|secs?|s|metres?|meters?|m)", text
        )
        if match:
            if (unit == "seconds") != match[2].startswith("s"):
                return Grade(
                    False,
                    "wrong_unit",
                    "数字后面的单位和比较对象不一致。" + TARGETS[key].clue,
                )
            if {"ten": "10", "forty": "40"}.get(match[1], match[1]) == str(
                facts["gap"]
            ):
                return Grade(True, "quantity", "差值和单位都正确。")
            return Grade(False, "wrong_gap", "单位正确。再用较大的数减去较小的数。")
    elif key == "comparison":
        useful = re.search(
            r"\b(?:faster|quicker|fastest|quickest|less time|saves? time|shorter|shortest|less distance)\b",
            text,
        )
        if useful and (facts["metric"] == "seconds") != (
            useful[0]
            in (
                "faster",
                "quicker",
                "fastest",
                "quickest",
                "less time",
                "save time",
                "saves time",
            )
        ):
            return Grade(
                False, "comparison", "请区分时间更短与路程更短。" + TARGETS[key].clue
            )
        if (
            useful
            and contains(text[: useful.start()], facts["name"])
            and not contains(text[: useful.start()], facts["other"])
            and not re.search(r"\b(?:not|isn't|never)\b", text)
        ):
            return Grade(True, "comparison", "你把正确的路线与比较词联系起来了。")
    elif key == "via":
        if (
            contains(text, facts["name"])
            and contains(text, facts["side"])
            and re.search(r"\b(?:via|through|along)\b", text)
            and not re.search(r"\b(?:not|left|never)\b", text)
            and not contains(text, facts["wrong"])
        ):
            return Grade(True, "direction", "方向和路线名称相符。")
    elif (
        key == "detour"
        and contains(text, facts["name"])
        and not contains(text, facts["other"])
        and not re.search(r"\b(?:not|closed|avoid|never)\b", text)
    ):
        return Grade(True, "detour", "选对了仍然开放的无台阶路线。")
    return Grade(False, key, TARGETS[key].clue + " 再试一次。")


def assess(item, level, answer, pointing=None):
    from .mandatory import grade_task
    from .writing import grade_writing

    if item.facts.get("kind") == "writing":
        return grade_writing(item, answer)
    if item.facts.get("kind") in ("quiz", "exchange"):
        return grade_task(item, answer, pointing)
    key = item.target
    if key in ("destination", "via", "comparison", "units", "detour"):
        return _speaking(item, answer)
    if item.facts.get("gap_fill"):
        acceptable = {
            norm(item.example),
            *(norm(s) for s in item.facts.get("alternatives", [])),
        }
        if norm(answer) in acceptable:
            return Grade(True, "verified", "和教材原文一致。")
        return Grade(False, "detail", TARGETS[key].clue + " 只填空缺的部分。")
    # The local rubric verifies a language feature, not the truth of a claim.
    text = norm(answer)
    tokens = words(text)
    if len(tokens) < minimum(level) or len(set(tokens)) < 5:
        return Grade(
            False, "length", f"再补充一个具体细节，至少写 {minimum(level)} 个英文单词。"
        )
    if not contains(text, item.anchor):
        return Grade(
            False, "context", f"请把本题关键词 {item.anchor} 放进你的英文表达里。"
        )
    match = re.search(TARGETS[key].pattern, text)
    if not match or len(words(text[match.end() :])) < 3:
        return Grade(False, "structure", TARGETS[key].clue)
    return Grade(
        True,
        "structure_met",
        f"用到了 {item.anchor}，也练到了「{TARGETS[key].label}」的句式。本次只检查表达要求。",
    )
