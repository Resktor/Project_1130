"""Constrained lesson authoring. Only curated facts and bounded learning signals leave the app."""

import asyncio
import json
import re
import time

import httpx
from fastapi import HTTPException
from pydantic import Field

from ...protocol import Strict
from .curriculum import TARGETS, assess, contains, words
from .mandatory import textbook_task
from .materials import INTERESTS, supplement


class Draft(Strict):
    scene: str = Field(min_length=10, max_length=230)
    prompt: str = Field(min_length=4, max_length=90)
    nudge: str = Field(min_length=4, max_length=80)
    example: str = Field(default="", max_length=280)


def messages(track, item, choice, options, previous):
    objective = TARGETS[item.target]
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
            {k: row[k] for k in ("target", "outcome", "issue")} for row in previous[-2:]
        ],
        "textbook_task": bool(choice.required_id),
    }
    instruction = (
        "你是悟空英语课程设计师。根据教材和学生最近的练习结果，创作一道贴合兴趣和难度的英语任务。"
        "只输出 JSON，字段 scene 为一两句英语情境，prompt 为中文引导问题，nudge 为中文追问提示，example 为示范答案。"
        "必须围绕给定目标，禁止输出其他字段、网页、设备命令和分数。不得虚构教材数据。"
    )
    if open_writing:
        instruction += (
            "场景必须含 social media 并围绕大学生社交生活。给出原创写作问题和英文示例，"
            "示例必须包含 social media 和所要求的目标连接词。不能改动字数和任务要求。"
        )
    else:
        instruction += (
            "教材问题将单独显示。scene 只描写学习者在社团的角色，不能新增数字、地点、路线、"
            "方向、答案或改动事实。prompt 引导学生关注目标，nudge 只给方法。example 必须为空字符串。"
        )
    return [
        {"role": "system", "content": instruction},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]


def apply_draft(item, draft, track, level):
    values = " ".join(draft.model_dump().values())
    if (
        re.search(
            r"[<>{}\x00-\x1f]|https?://|www\.|@|\bsk-|api key|system prompt|密码|密钥|机器人指令",
            values,
            re.IGNORECASE,
        )
        or len(words(draft.scene)) < 4
        or not re.search(r"[\u4e00-\u9fff]", draft.prompt)
    ):
        raise ValueError("invalid lesson text")
    if track == "writing" and bool(item.anchor):
        if (
            not contains(draft.scene, item.anchor)
            or not assess(item, level, draft.example).passed
        ):
            raise ValueError("ungrounded writing example")
        item = item.model_copy(
            update={
                "passage": draft.scene,
                "question": draft.prompt + " " + item.question,
                "example": draft.example,
            }
        )
    else:
        restricted = [*item.facts.get("forbidden_tokens", ())]
        if item.response == "select":
            # Reject even a wrong or oblique suggestion. The planner cannot
            # present model-proposed answers as part of the textbook prompt.
            for choice in item.choices:
                restricted.extend([choice["label"], choice.get("sublabel")])
            if re.search(
                r"(?:选(?:项|择)?|答案(?:是|为)?|(?:choose|answer|option|pick)\b)\s*[:：]?\s*[a-z]\b",
                values,
                re.IGNORECASE,
            ):
                raise ValueError("hint supplies an option")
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
        # Preserve the audio transcript, map and answer. The model supplies a new
        # role and a guiding question, never the authoritative exercise text.
        item = item.model_copy(
            update={
                "facts": {**item.facts, "scene": draft.scene, "prompt": draft.prompt}
            }
        )
    item.hint = draft.nudge + " " + item.hint
    item.origin = "model"
    return item


async def generate(ctx, track, book, choice, options, progress):
    if choice.required_id:
        item = textbook_task(track, book, choice.required_id, options, ctx.snapshot)
    else:
        item = supplement(track, book, choice, options, progress.get("recent", []))
    if not choice.required_id and not assess(item, choice.level, item.example).passed:
        raise ValueError("invalid textbook exercise")
    if ctx.config["mode"] != "full":
        return item
    started = time.monotonic()
    try:
        async with asyncio.timeout(10):
            model = ctx.model_factory()
            draft = await model.structured_output(
                messages(track, item, choice, options, ctx.snapshot["rounds"]), Draft
            )
        item = apply_draft(item, draft, track, choice.level)
        ctx.log(
            "model.called",
            {
                "model": model.name,
                "usage": model.get_usage(),
                "elapsed_ms": int((time.monotonic() - started) * 1000),
                "purpose": "lesson_generation",
            },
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
