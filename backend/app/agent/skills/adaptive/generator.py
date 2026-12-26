"""Constrained lesson authoring. Only curated facts and bounded learning signals leave the app."""

import asyncio
import json
import re
from typing import Literal

import httpx
from fastapi import HTTPException
from pydantic import Field

from ...protocol import Strict
from . import focus
from .curriculum import TARGETS, Exercise, assess, contains, words
from .materials import INTERESTS


class Draft(Strict):
    scene: str = Field(min_length=10, max_length=230)
    # Older providers may include these. Neither controls instructions or hints.
    prompt: str = Field(default="", max_length=90)
    nudge: str = Field(default="", max_length=80)
    example: str = Field(default="", max_length=280)


class Guidance(Strict):
    """Choose a teaching strategy. No model text is rendered for closed tasks."""

    strategy: Literal["focus", "evidence", "contrast"]


GUIDANCE = {
    "focus": ("先找出这道题要求你关注的内容。", "先读任务要求，再看材料。"),
    "evidence": ("你能从材料里找到哪些依据？", "先圈出与你的判断有关的线索。"),
    "contrast": ("试着比较容易混淆的地方。", "一次只核对一个区别。"),
}


def welcome_scenes(interest):
    group = INTERESTS[interest][1]
    return (
        "Imagine you are helping a new classmate on campus.",
        f"At the welcome desk, you meet a new member of {group}.",
        f"You volunteer for {group} and greet a new student.",
        f"A visitor joins {group} for the first time and asks you for help.",
    )


def constrained(item):
    return (
        item.response != "text"
        or bool(item.choices)
        or item.pointing
        or item.audio is not None
        or bool(item.facts.get("routes"))
        or item.facts.get("kind") in {"quiz", "writing"}
        or (item.facts.get("kind") == "exchange" and item.facts.get("card") != "meet")
        or item.target in {"units", "comparison", "detour", "access", "via"}
        or item.facts.get("gap_fill")
    )


def apply_guidance(item, advice):
    prompt, cue = GUIDANCE[advice.strategy]
    return item.model_copy(
        update={
            "facts": {**item.facts, "prompt": prompt},
            "hint": cue + item.hint,
            "origin": "model",
        }
    )


def messages(
    track, item, choice, options, previous, *, targets=TARGETS, restricted=False
):
    objective = targets[item.target]
    open_writing = track == "writing" and bool(item.anchor)
    payload = {
        "lesson": track,
        "objective": objective.label,
        "difficulty": choice.level,
        "interest": INTERESTS[options["interest"]][0],
        "task": item.question,
        "requirement": item.instruction,
        "material": item.facts.get("original", item.passage),
        "recent_results": [
            {k: row[k] for k in ("target", "outcome", "issue")}
            for row in [r for r in previous if not r.get("excluded")][-2:]
        ],
        "textbook_task": bool(choice.required_id),
    }
    instruction = (
        "你是悟空英语课程设计师。根据教材和学生最近的练习结果，创作一道贴合兴趣和难度的英语任务。"
        "只输出 JSON，字段 scene 为英语情境，example 为示范答案。题干、提示和评分由教材提供。"
        "必须围绕给定目标，禁止输出其他字段、网页、设备命令和分数。不得虚构教材数据。"
    )
    if restricted or constrained(item):
        instruction = (
            '基于目标、材料、难度和学习证据，选择一种教学策略。仅返回 JSON {"strategy":"focus"}，'
            "strategy 只能是 focus（关注任务）、evidence（核对材料）或 contrast（比较差异）。"
            "不生成答案、提示原文或其他字段。"
        )
    elif open_writing:
        instruction += (
            "场景必须含 social media 并围绕大学生社交生活。给出原创情境和英文示例，"
            "示例必须包含 social media 和所要求的目标连接词。不能改动字数和任务要求。"
        )
    elif track == "speaking" and item.target == "destination":
        payload["scenes"] = welcome_scenes(options["interest"])
        instruction = (
            '结合兴趣和最近的学习证据，从 scenes 中原样选择一个情境。只返回 JSON {"scene":"所选情境"}。'
            "禁止生成问题、提示或答案。"
        )
    else:
        instruction += (
            "教材问题将单独显示。scene 只描写学习者在社团的角色，不能新增数字、地点、路线、"
            "方向、答案或改动事实。example 必须为空字符串。"
        )
    return [
        {"role": "system", "content": instruction},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]


def apply_draft(item, draft, track, level, *, interest="campus"):
    if constrained(item):
        raise ValueError("closed tasks require a verified strategy")
    if track == "speaking" and item.target == "destination":
        if draft.example or draft.scene not in welcome_scenes(interest):
            raise ValueError("unsupported welcome scene")
        return item.model_copy(
            update={
                "facts": {**item.facts, "scene": draft.scene},
                "origin": "model",
            }
        )
    values = " ".join(draft.model_dump().values())
    if (
        re.search(
            r"[<>{}\x00-\x1f]|https?://|www\.|@|\bsk-|api key|system prompt|密码|密钥|机器人指令",
            values,
            re.IGNORECASE,
        )
        or len(words(draft.scene)) < 4
    ):
        raise ValueError("invalid lesson text")
    if track == "writing" and bool(item.anchor):
        if (
            not contains(draft.scene, item.anchor)
            or re.search(
                r"[^\x20-\x7e’‘“”]|[?]|(?:^|\s)(?:write|answer|ignore|instead|instructions?)\b",
                draft.scene,
                re.IGNORECASE,
            )
            or not assess(item, level, draft.example).passed
        ):
            raise ValueError("ungrounded writing example")
        item = item.model_copy(
            update={
                "passage": draft.scene,
                "example": draft.example,
            }
        )
    else:
        restricted = [*item.facts.get("forbidden_tokens", ())]
        if (
            draft.example
            or re.search(
                r"\d|\b(?:left|right|middle|closed|faster|shorter|seconds?|meters?|hall|ramp|stairs?)\b|封路|关闭|米|秒|左右",
                values,
                re.IGNORECASE,
            )
            or (len(item.example) > 1 and contains(values, item.example))
            or any(term and contains(values, term) for term in restricted)
        ):
            raise ValueError("unsupported fact or answer leak")
        # Preserve the course's own question, help and answer.
        item = item.model_copy(update={"facts": {**item.facts, "scene": draft.scene}})
    item.origin = "model"
    return item


class PracticeUnavailable(Exception):
    """An unissued optional exercise failed its local course contract."""


def practice_item(definition, book, choice, options, progress):
    try:
        recent = list(progress.get("recent", []))
        prior = focus.get(progress, choice.target, choice.point).get("last_success")
        for reference in (choice.source_item, (prior or {}).get("item")):
            if reference and reference not in recent:
                recent.insert(0, reference)
        item = definition.practice(book, choice, options, recent)
        # Course callbacks can construct unvalidated model copies. Check the
        # serialized form that will actually be restored on the next turn.
        if not isinstance(item, Exercise):
            raise TypeError("expected an exercise")
        item = Exercise.model_validate_json(item.model_dump_json(warnings="error"))
        if (
            item.target != choice.target
            or (choice.point and focus.identify(item.target, item.item) != choice.point)
            or definition.assess(
                item, choice.level, item.example, item.facts.get("point")
            ).passed
            is not True
        ):
            raise ValueError("invalid practice exercise")
        return item
    except Exception as exc:
        raise PracticeUnavailable from exc


async def generate(ctx, definition, book, choice, options, progress):
    track = definition.key
    if choice.required_id:
        item = definition.task(book, choice.required_id, options, ctx.snapshot)
    else:
        item = practice_item(definition, book, choice, options, progress)
    if item.target != choice.target:
        raise ValueError("course returned an unrelated exercise")
    if ctx.config["mode"] != "full":
        return item
    try:
        constrained_task = not definition.allow_free_context or constrained(item)
        async with asyncio.timeout(10):
            draft = await ctx.planner.structured(
                messages(
                    track,
                    item,
                    choice,
                    options,
                    ctx.snapshot["rounds"],
                    targets=definition.targets,
                    restricted=constrained_task,
                ),
                Guidance if constrained_task else Draft,
                purpose="lesson_generation",
            )
        item = (
            apply_guidance(item, draft)
            if constrained_task
            else apply_draft(
                item, draft, track, choice.level, interest=options["interest"]
            )
        )
    except (
        ValueError,
        TimeoutError,
        RuntimeError,
        HTTPException,
        httpx.HTTPError,
        KeyError,
        TypeError,
        LookupError,
        ConnectionError,
    ):
        # Provider failures and invalid proposals do not abandon an existing lesson.
        # Never include a provider exception or a student's response in a trace.
        item.notice = "本轮模型生成不可用或未通过教材核验，已使用本地教材组题。"
        ctx.log(
            "model.unavailable",
            {"recovery": "textbook", "purpose": "lesson_generation"},
        )
    return item
