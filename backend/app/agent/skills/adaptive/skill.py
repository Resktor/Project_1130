"""Course-independent orchestration of a short, adaptive textbook lesson."""

import asyncio
import time

from fastapi import HTTPException

from ...protocol import uid
from ...skill import Skill
from . import catalog, coaching, evidence, focus, planner, voice
from .clarification import clarify
from .curriculum import Exercise, assess
from .generator import PracticeUnavailable, generate
from .tracks import Courses


class Textbook(Skill):
    skill_id = "textbook"
    retain_dialogue = False
    description = "教材个性化课堂"
    learning_objectives = "围绕所选教材独立完成任务，并迁移到新的情境"
    prompts = "根据教材、目标和学习证据设计下一个任务。"
    success_criteria = "原文、地图事实或明确的语言表达要求通过本地核验"
    completion_conditions = "完成本课计划，保留需复练的知识点"
    assessment_policy = staticmethod(assess)
    versioned_events = frozenset({"text", "voice", "point", "click", "help"})
    required_tools = (
        "tablet.show_question",
        "tablet.show_feedback",
        "robot.expression",
        "robot.speak",
    )

    def __init__(self, courses=(), *, store=None):
        self.courses = Courses(courses)
        self.memory = catalog.TextbookMemory(self.courses, store=store)
        self.voice_turns = voice.VoiceTurns()

    def validate_settings(self, settings):
        if (
            not settings.course
            or settings.mode not in ("full", "demo")
            or settings.use_legacy_profile
            or settings.previous_session_id
        ):
            raise HTTPException(422, "select a textbook and a chapter")
        with self.memory.store.transaction() as c:
            try:
                track, _, content = catalog.book(c, settings.course.unit)
                if track not in self.courses.by_key:
                    raise LookupError("course not installed")
            except LookupError:
                raise HTTPException(404, "教材不存在") from None
        if content["catalog"]["book"]["id"] != settings.course.book:
            raise HTTPException(404, "本书没有该章节")

    def validate_activation(self, c, state):
        # New sessions must also respect paused work. If an older database
        # has duplicate paused sessions, the learner can resume any one of them.
        other = c.execute(
            """SELECT id FROM agent_session
               WHERE owner=? AND student=? AND id<>?
                 AND json_extract(config,'$.skill')='textbook'
                 AND json_extract(config,'$.course.unit')=?
                 AND (status='running' OR (status='paused' AND ?='created'))
               ORDER BY (status='running') DESC, rowid LIMIT 1""",
            (
                state["owner"],
                state["student"],
                state["id"],
                state["config"]["course"]["unit"],
                state["status"],
            ),
        ).fetchone()
        if other:
            raise HTTPException(
                409,
                "本章已有课堂，请先继续或结束原课堂。",
                headers={"X-Existing-Session": other["id"]},
            )

    def suppress_hint(self, ctx):
        return True

    async def run(self, ctx):
        snap, event = ctx.snapshot, ctx.event
        options = ctx.config.get("course")
        if not options:
            raise HTTPException(422, "select a course")
        if event.type == "click" and event.text in ("invite", "dismiss"):
            coaching.invite(ctx)
            return ctx.progress()
        if snap.get("invitation") and event.type == "help":
            snap["declined"] = 0
        snap.update(activity=time.time(), invitation=False)
        snap.pop("clarification", None)
        if event.type == "ready":
            snap.update(
                rounds=[], quiet=options["quiet"], offered=True, mandatory_done=0
            )
            await self.prepare(ctx)
        elif event.type == "click":
            if event.text in ("quiet_on", "quiet_off"):
                snap["quiet"] = event.text == "quiet_on"
                snap["robot"] = {
                    "expression": "silent" if snap["quiet"] else "smile",
                    "mode": "simulated",
                }
                return ctx.progress()
            if event.text.startswith(("ask ", "consult ")) and not snap["graded"]:
                mode, _, question = event.text.partition(" ")
                reply, assisted = await clarify(
                    ctx, question, store=self.memory.store, consult=mode == "consult"
                )
                snap["clarification"] = reply
                if assisted:
                    snap["assisted"] = True
                    self.observe(ctx, "support", "clarification")
            elif (
                event.text == "next"
                and snap["graded"]
                or (
                    event.text == "change"
                    and not snap["graded"]
                    and not snap["required_id"]
                )
            ):
                await self.prepare(ctx)
            elif (
                event.text == "skip" and not snap["graded"] and not snap["required_id"]
            ):
                self.finish_item(ctx, "skipped", "skip", "已跳过本题，不计入对错。")
            elif event.text != "repeat":
                raise HTTPException(409, "invalid lesson action")
        elif event.type == "help" and not snap["graded"]:
            item = Exercise.model_validate(snap["exercise"])
            snap["assisted"] = True
            snap["feedback"] = coaching.hint(snap, item)
            snap["help_count"] = snap.get("help_count", 0) + 1
            self.observe(ctx, "support", "help")
        elif event.type in ("text", "voice") and not snap["graded"]:
            if not voice.confident(snap, event):
                snap["feedback"] = "没有听清，请再说一次或改用文字。这次不计入对错。"
            else:
                self.evaluate(ctx)
        else:
            raise HTTPException(409, "answer or select the next exercise")
        # Optional prompts in this course are shown by the student-facing client.
        snap["offered"] = True
        await self.render(ctx)
        return ctx.progress()

    async def prepare(self, ctx):
        snap = ctx.snapshot
        options = ctx.config["course"]
        with self.memory.store.transaction() as c:
            track, revision, book = catalog.book(
                c, options["unit"], snap.get("book_revision")
            )
            version, _, progress = catalog.learner(c, catalog.scope_for(ctx))
        ctx.local["planned_revision"] = version
        progress["track"] = track
        definition = self.courses.by_key[track]
        if "syllabus" not in snap:
            scenario = definition.scenario(progress) if definition.scenario else None
            tasks = definition.syllabus(book, scenario)
            snap.update(
                syllabus=tasks,
                scenario=scenario,
                mandatory_total=len(tasks),
                extras=planner.initial_extras(tasks, progress),
            )
        changing = ctx.event.type == "click" and ctx.event.text == "change"
        notice = ""
        # Each retry removes exactly one unissued extra from this lesson.
        # The target's learning state and all mandatory steps stay intact.
        while True:
            choice = planner.plan(
                snap["syllabus"],
                snap["extras"],
                progress,
                snap["rounds"],
                remaining=snap["deadline"] - time.time(),
                prerequisites=definition.prerequisites,
                changing=changing,
            )
            if not choice:
                if (
                    notice
                    and snap["mandatory_done"] == snap["mandatory_total"]
                    and all(row["done"] for row in snap["extras"])
                ):
                    snap["exercise"]["notice"] = notice
                    planner.refresh_totals(snap)
                    return
                raise HTTPException(409, "lesson complete")
            try:
                item = await generate(ctx, definition, book, choice, options, progress)
                item.notice = notice + item.notice
                break
            except PracticeUnavailable:
                if choice.extra_index is None:
                    raise
                ctx.committed_events.append(
                    (
                        "lesson.practice_unavailable",
                        {
                            "target": choice.target,
                            "recovery": "keep" if changing else "defer",
                        },
                    )
                )
                if changing:
                    snap["exercise"]["notice"] = (
                        "暂时无法换题，已保留本题。可以继续回答或跳过这道加练。"
                    )
                    return
                snap["extras"].pop(choice.extra_index)
                notice = "部分加练暂时不可用，已保留复习记录。教材进度不受影响。"
        # A prerequisite affects scaffolding, never the text or answer key.
        for key, label in definition.prerequisites.get(choice.target, ()):
            if progress["targets"].get(key, {}).get("priority"):
                item.hint = (
                    f"先复习「{label}」。"
                    + definition.targets[key].clue
                    + " "
                    + item.hint
                )
                break
        previous = (
            evidence.form_attempt(snap, item.item, changing)
            if (
                track == "listening"
                and choice.point == "past"
                and choice.extra_index is not None
            )
            else {}
        )
        snap.update(
            task=uid(),
            track=track,
            book_revision=revision,
            title=book["catalog"]["title"],
            book_title=book["catalog"]["book"]["title"],
            number=len(snap["rounds"]) + 1,
            total=len(snap["syllabus"]) + len(snap["extras"]),
            required_id=choice.required_id,
            extra_index=choice.extra_index,
            extra_total=len(snap["extras"]),
            exercise=item.model_dump(),
            attempts=0,
            last_issue=choice.issue,
            help_count=0,
            graded=False,
            assisted=item.shows_answer_clue(),
            level=choice.level,
            reason=choice.reason,
            feedback="",
            target=focus.label(definition.targets, choice.target, item.item, track),
        )
        snap.pop("example", None)
        snap.pop("outcome", None)
        snap.pop("retry_prior", None)
        snap.update(previous)
        ctx.committed_events.append(
            (
                "lesson.planned",
                {"target": choice.target, "source": item.origin, "level": choice.level},
            )
        )

    def evaluate(self, ctx):
        snap = ctx.snapshot
        evidence.check_playback(
            snap["task"], snap["exercise"], ctx.event.played_task, snap["track"]
        )
        item = Exercise.model_validate(snap["exercise"])
        definition = self.courses.by_key[snap["track"]]
        grade = definition.assess(
            item, snap["level"], ctx.event.text, ctx.event.pointing
        )
        played = bool(ctx.event.played_task)
        grade = evidence.record_playback(item, grade, played, snap["track"])
        if (
            played
            and evidence.playback_kind(snap["track"], item.target, item.item)
            == "answer_audio"
        ):
            snap["assisted"] = True
        if grade.passed is None:
            snap["feedback"] = grade.feedback
            ctx.committed_events.append(("lesson.ungraded", {"issue": grade.issue}))
            return
        if definition.record:
            definition.record(snap, ctx.event.text, grade)
        if grade.passed:
            snap["assisted"] = snap["assisted"] or item.shows_answer_clue()
            outcome = (
                "assisted"
                if snap["assisted"]
                else "revised"
                if snap["attempts"]
                else "independent"
            )
            self.finish_item(ctx, outcome, grade.issue, grade.feedback)
        else:
            snap["last_issue"] = grade.issue
            snap["attempts"] += 1
            if snap["attempts"] >= 2:
                self.finish_item(
                    ctx, "failed", grade.issue, grade.feedback + " 先看看示范。"
                )
            else:
                snap["feedback"] = grade.feedback
                self.observe(ctx, "miss", grade.issue)

    @staticmethod
    def observe(ctx, outcome, issue):
        snap = ctx.snapshot
        item = snap["exercise"]
        ctx.local["evidence"] = {
            "outcome": outcome,
            "issue": issue,
            "target": item["target"],
            "item": item["item"],
            "instance": snap["task"],
        }

    def finish_item(self, ctx, outcome, issue, feedback):
        snap = ctx.snapshot
        self.observe(ctx, outcome, issue)
        snap["rounds"].append(
            {
                **ctx.local["evidence"],
                "level": snap["level"],
                "required_id": snap["required_id"],
                "extra_index": snap["extra_index"],
                "label": snap["target"],
            }
        )
        if snap["required_id"] is not None:
            snap["mandatory_done"] += 1
        planner.finish(
            snap["extras"],
            snap["rounds"][-1],
            outcome,
            snap["mandatory_done"],
            snap.get("last_issue") or issue,
            snap["track"],
        )
        # Project the same update as the pending evidence transaction. Doing
        # this before completion also handles mastery on the last required item.
        progress = ctx.local["progress"]
        progress["track"] = snap["track"]
        planner.learn(
            progress, ctx.local["evidence"], ctx.state["id"], now=snap["activity"]
        )
        planner.reconcile(snap["extras"], progress)
        snap.update(graded=True, outcome=outcome, feedback=feedback)
        planner.refresh_totals(snap)
        if outcome == "failed":
            item = snap["exercise"]
            keys = item["example"].split(",")
            names = {r["id"]: r["label"] for r in item["choices"]}
            if item["response"] == "fields":
                snap["example"] = "\n".join(
                    f"{k} · {names.get(v, v)}"
                    for k, v in zip(item["fields"], item["example"].splitlines())
                )
            else:
                snap["example"] = (
                    " → ".join(names.get(k, k) for k in keys)
                    if item["choices"]
                    else item["example"]
                )

    @staticmethod
    async def render(ctx):
        snap = ctx.snapshot
        item = snap["exercise"]
        feedback = snap.get("clarification") or snap["feedback"]
        await ctx.call(
            "tablet.show_feedback" if feedback else "tablet.show_question",
            {"text": (feedback or item["question"])[:500]},
        )
        if snap["quiet"]:
            snap["robot"] = {"mode": "simulated", "expression": "silent"}
            return
        expression = (
            "smile"
            if not feedback
            else "grin"
            if snap.get("outcome") in ("assisted", "independent", "revised")
            else "thinking"
        )
        line = feedback or item["question"]
        snap["robot"] = {"mode": "simulated", "expression": expression, "line": line}

        async def optional(tool, args):
            try:
                await ctx.call(tool, args)
            except (
                TimeoutError,
                ConnectionError,
                PermissionError,
                NotImplementedError,
            ):
                ctx.log("channel.degraded", {"tool": tool, "recovery": "tablet"})
                snap["robot"]["error"] = "悟空部分功能暂时不可用，可在屏幕上继续。"

        # The screen is already up. Missing expression or gesture clips must
        # not suppress a supported voice channel, or the reverse.
        async with asyncio.TaskGroup() as group:
            group.create_task(optional("robot.expression", {"name": expression}))
            group.create_task(
                optional(
                    "robot.speak",
                    {
                        "text": line[:500],
                        "rate": 0.85 if snap["level"] == "easy" else 0.9,
                    },
                )
            )
            if ctx.config["motion"] == "preview":
                group.create_task(
                    optional(
                        "robot.gesture",
                        {"name": "nod" if expression == "grin" else "rest"},
                    )
                )

    def summary(self, ctx):
        return {
            "unit": ctx.config["course"]["unit"],
            "completed": len(ctx.snapshot["rounds"]),
        }
