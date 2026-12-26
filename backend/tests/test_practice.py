"""Opt-in local practice with a simulated clock, a fresh DB and no provider."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi import HTTPException
from pydantic import ValidationError

from app import db
from app import speaking_workshop as course
from app.agent import create_runtime
from app.agent.api import PreferenceUpdate
from app.agent.personalization import repository as repo
from app.agent.personalization.offers import response_times
from app.agent.personalization.student import DAY, Assessment
from app.agent.proactive import ProactivePolicy, Signals
from app.agent.protocol import Event, Settings
from app.agent.skills.speaking.practice_cards import CLUES, REVIEWS, choose
from app.agent.store import transaction


class Policy(unittest.TestCase):
    def test_precedence_and_next_wake(self):
        def decide(kind="silence", now=120, **kw):
            return ProactivePolicy.decide(
                Signals(last_activity=100, consent=True, **kw), kind, now
            )

        self.assertEqual(decide("help", busy=True, active=False).action, "stop")
        self.assertEqual(decide("help", busy=True).reason, "busy")
        self.assertEqual(
            decide("help", quiet=True, shown_count=3).action, "answer_help"
        )
        self.assertEqual(decide(now=119).next_check_at, 120)
        self.assertEqual(decide(now=120).action, "offer_hint")
        self.assertEqual(decide("asr_failure", misses=2).strategy, "switch_text")
        self.assertEqual(decide("ready", review_due=True).action, "offer_review")
        self.assertEqual(decide("hand", now=100).reason, "raised_hand")
        self.assertEqual(decide(now=102, errors=2).next_check_at, 103)
        self.assertEqual(decide(now=103, errors=2).reason, "repeated_error")
        self.assertEqual(decide("hand", last_shown=105).next_check_at, 165)
        self.assertEqual(decide("hand", last_shown=105, cooldown=90).next_check_at, 195)
        self.assertEqual(decide(quiet_until=450).next_check_at, 450)
        for key in (
            "busy",
            "quiet",
            "shown_here",
            "has_offer",
            "already_helped",
            "shown_count",
        ):
            d = decide(**{key: 3 if key == "shown_count" else True})
            self.assertEqual((d.action, d.next_check_at), ("wait", None))

    def test_event_payloads_are_disjoint(self):
        for fields in [
            {"type": "activity", "activity": "hidden"},
            {"type": "activity", "version": 1, "activity": "hidden", "text": "draft"},
            {"type": "review_answer", "version": 1, "text": "where"},
            {
                "type": "review_answer",
                "version": 1,
                "offer_id": "i",
                "text": "where",
                "response": "shown",
            },
            {"type": "text", "text": "Hi", "offer_id": "i"},
            {"type": "offer_response", "version": 2, "offer_id": "id"},
            {"type": "offer_response", "offer_id": "i", "response": "shown"},
            {"type": "silence", "activity": "foreground"},
        ]:
            with self.subTest(fields=fields), self.assertRaises(ValidationError):
                Event(**fields)

    def test_banks_cover_all_registered_prompts(self):
        for scenario in ("A", "B"):
            self.assertEqual(set(CLUES), {c.key for c in course.cards(scenario)})
        for concept in REVIEWS:
            first, a = choose(concept, "main")
            second, b = choose(concept, first)
            self.assertNotEqual(first, second)
            self.assertNotEqual(a.prompt, b.prompt)
            self.assertTrue(a.grade(a.answer.upper()))
            self.assertTrue(b.grade(b.answer.upper()))
            self.assertIsNone(a.grade("a long and unrelated answer"))


class Practice(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.object(db, "DEFAULT_DB_PATH", Path(folder) / "practice.db")
        )
        self.enterContext(
            patch.dict(
                os.environ,
                PERSONALIZATION_MODE="sandbox",
                PROACTIVE_ENABLED="1",
                REVIEW_ENABLED="1",
                WUKONG_REVIEW_TIMEZONE="",
            )
        )
        self.clock = self.enterContext(patch("time.time", return_value=1800000000))
        self.scope = repo.Scope("owner", "person", "simulated")
        self.runtime()

    def runtime(self):
        self.r = create_runtime()
        self.r.model = Mock(
            side_effect=AssertionError("practice must never request a model")
        )
        self.r.initialize()
        self.m = self.r.memory.for_skill("speaking")

    async def asyncTearDown(self):
        await self.r.shutdown()
        self.r.model.assert_not_called()

    @property
    def now(self):
        return self.clock.return_value

    def advance(self, seconds):
        self.clock.return_value += seconds

    def prefs(self, proactive=True, review=True, scope=None):
        scope = scope or self.scope
        current = self.m.preferences(scope)
        self.m.update_preferences(
            scope,
            PreferenceUpdate(
                expected_revision=current["revision"],
                proactive=proactive,
                review_enabled=review,
            ),
        )
        self.r.refresh_practice(scope)

    def state(self):
        return self.r.get_state(self.sid, self.scope.owner)

    def snap(self):
        return self.state()["snapshot"]

    def coach(self):
        return self.snap()["coach"]

    async def wait(self, job, expected="completed"):
        if self.sid in self.r.bus.workers:
            await self.r.bus.workers[self.sid]
        info = self.r.store.job(job["id"], self.scope.owner)
        self.assertEqual(info["status"], expected, info)
        return info

    async def start(self, **kw):
        self.sid = self.r.create_session(
            self.scope.owner,
            Settings(student=self.scope.student, mode="practice", **kw),
        )["id"]
        return await self.wait(self.r.start(self.sid, self.scope.owner))

    def stop(self):
        self.r.stop(self.sid, self.scope.owner)

    async def send(self, kind, text="", expected="completed", **payload):
        payload.setdefault("version", self.state()["version"])
        event = Event(type=kind, text=text, **payload)
        return await self.wait(
            self.r.submit_event(self.sid, self.scope.owner, event), expected
        )

    async def respond(self, response, **kw):
        return await self.send(
            "offer_response",
            offer_id=self.coach()["offer"]["id"],
            response=response,
            **kw,
        )

    def evidence(self):
        return self.m.evidence(self.scope, 2**62, 50)

    def query(self, sql, args=()):
        with transaction() as c:
            return [tuple(r) for r in c.execute(sql, args)]

    def due(self):
        return self.query("SELECT due,stage,state,offer_id FROM review_plan")

    def seed(
        self,
        *,
        concept="destination.ask",
        result="assisted_correct",
        number=1,
        scope=None,
    ):
        with transaction() as c:
            for i in range(number):
                repo.record(
                    c,
                    scope or self.scope,
                    f"lesson{i}",
                    f"e{i}",
                    f"task{i}",
                    concept,
                    Assessment(item_id=f"card{i}", result=result, revised=False),
                    self.now - DAY,
                )

    async def test_opt_in_and_single_session(self):
        cfg = Settings(student="person", mode="practice")
        with (
            patch.dict(os.environ, PERSONALIZATION_MODE="shadow"),
            self.assertRaises(HTTPException),
        ):
            self.r.create_session("owner", cfg)
        for option in (
            {"skill": "writing"},
            {"previous_session_id": "x"},
            {"use_legacy_profile": True},
        ):
            with self.assertRaises(HTTPException):
                self.r.create_session(
                    "owner", Settings(student="person", mode="practice", **option)
                )
        self.prefs(scope=self.scope._replace(source="real"))
        self.prefs(scope=self.scope._replace(owner="other"))
        self.prefs(scope=self.scope._replace(student="other"))
        await self.start()
        self.assertFalse(self.coach()["proactive"])
        self.assertIsNone(self.coach()["next_check_at"])
        self.assertEqual(len(self.r.timers[self.sid]), 1)
        other = self.r.create_session("owner", cfg)["id"]
        with self.assertRaises(HTTPException):
            self.r.start(other, "owner")
        self.assertEqual(self.r.get_state(other, "owner")["status"], "created")
        self.advance(45)
        await self.send("silence")
        self.assertNotIn("offer", self.coach())
        await self.send("help")
        self.assertIn("where", self.coach()["hint"])

    async def test_live_preferences_and_switches(self):
        self.prefs()
        self.seed()
        with patch.dict(os.environ, REVIEW_ENABLED="0"):
            await self.start()
            self.assertNotIn("offer", self.coach())
        self.advance(20)
        await self.send("silence")
        offer = self.coach()["offer"]["id"]
        self.assertEqual(self.coach()["offer"]["strategy"], "keyword")
        version = self.state()["version"]
        self.prefs(False)
        self.assertNotIn("offer", self.coach())
        self.assertIsNone(self.coach()["next_check_at"])
        self.assertGreater(self.state()["version"], version)
        await self.send(
            "offer_response",
            response="shown",
            offer_id=offer,
            version=version,
            expected="failed",
        )
        self.prefs()
        with patch.dict(os.environ, PROACTIVE_ENABLED="0"):
            await self.send("silence")
            self.assertNotIn("offer", self.coach())
        self.assertEqual(self.query("SELECT status FROM coach_offer"), [("cancelled",)])

    async def test_busy_quiet_and_server_time(self):
        self.prefs()
        await self.start(visual_consent=True)
        self.advance(19)
        await self.send("silence")
        self.assertNotIn("offer", self.coach())
        for first, last in (
            ("editing_start", "editing_end"),
            ("hidden", "foreground"),
            ("playback_start", "playback_end"),
            ("quiet_on", "quiet_off"),
        ):
            await self.send("activity", activity=first)
            self.advance(23)
            await self.send("silence")
            await self.send("camera", "hand")
            self.assertNotIn("offer", self.coach())
            self.assertIsNone(self.coach()["next_check_at"])
            await self.send("activity", activity=last)
            self.assertEqual(self.coach()["next_check_at"], self.now + 20)
        await self.send("speech_start")
        await self.send("help")
        self.assertNotIn("hint", self.coach())
        self.advance(45)
        await self.send("silence")
        self.assertNotIn("offer", self.coach())
        await self.send("speech_end")
        await self.send("camera", "hand", confidence=0.4)
        self.assertNotIn("offer", self.coach())
        await self.send("camera", "hand")
        self.assertEqual(self.coach()["offer"]["reason"], "raised_hand")
        self.assertFalse(self.evidence())

    async def test_expiry_interruption_and_receipt_order(self):
        self.prefs()
        await self.start(visual_consent=True)
        await self.send("camera", "hand")
        offer = self.coach()["offer"]["id"]
        await self.respond("accepted", expected="failed")
        self.assertEqual(self.coach()["shown_count"], 0)
        self.advance(15)
        await self.send("silence")
        self.assertNotIn("offer", self.coach())
        self.assertIsNone(self.coach()["next_check_at"])
        await self.send("silence")
        await self.send(
            "offer_response", response="shown", offer_id=offer, expected="failed"
        )
        self.assertNotIn("offer", self.coach())
        await self.send("activity", activity="editing_start")
        await self.send("activity", activity="editing_end")
        self.advance(20)
        await self.send("silence")
        await self.send("text", "Where are you going?")
        self.assertEqual(self.coach()["task"], "access")
        self.assertEqual(self.evidence()[0]["result"], "independent_correct")
        self.assertEqual(
            self.query("SELECT status FROM coach_offer ORDER BY created"),
            [("expired",), ("cancelled",)],
        )

    async def test_declines_and_manual_help_never_grade_the_invitation(self):
        self.prefs()
        await self.start()
        for index in (0, 1):
            self.advance(20 if not index else 300)
            await self.send("silence")
            await self.respond("shown")
            await self.respond("dismissed")
            if not index:
                await self.send("text", "Where are you going?")
                self.assertEqual(self.coach()["next_check_at"], self.now + 300)
                self.assertEqual(self.evidence()[0]["result"], "independent_correct")
        self.assertTrue(self.coach()["quiet"])
        self.assertIsNone(self.coach()["next_check_at"])
        await self.send("text", "Help")
        self.assertIn("stairs", self.coach()["hint"])
        self.assertEqual(len(self.evidence()), 1)

    async def test_asr_failure_is_not_a_grade_or_scaffold(self):
        self.prefs()
        await self.start()
        await self.send("asr_failure")
        self.assertNotIn("offer", self.coach())
        await self.send("asr_failure")
        self.assertEqual(self.coach()["offer"]["strategy"], "switch_text")
        await self.respond("shown")
        await self.respond("accepted")
        self.assertIn("文字", self.coach()["hint"])
        self.assertFalse(self.evidence())
        await self.send("text", "Where are you going?")
        self.assertEqual(self.evidence()[0]["result"], "independent_correct")
        self.assertFalse(self.due())

    async def test_cross_lesson_review_and_retraction(self):
        self.prefs()
        await self.start()
        self.advance(20)
        await self.send("silence")
        await self.respond("shown")
        await self.respond("accepted")
        self.assertEqual(self.snap()["task"], "meet")
        self.assertEqual(self.snap()["lesson"]["workshop"]["answers"], [])
        await self.send("text", "Where are you going?")
        self.assertEqual(self.evidence()[0]["result"], "assisted_correct")
        initial = self.now + DAY
        self.assertEqual(self.due(), [(initial, 0, "due", None)])
        self.stop()
        self.advance(DAY)
        await self.start()
        oid = self.coach()["offer"]["id"]
        self.assertEqual(self.due(), [(initial, 0, "offered", oid)])
        await self.respond("shown")
        await self.send("review_answer", "where", offer_id=oid, expected="failed")
        await self.respond("accepted")
        self.assertIn("___", self.coach()["review"]["prompt"])
        await self.send(
            "review_answer",
            "a long unrelated sentence",
            offer_id=oid,
            expected="failed",
        )
        job = await self.send("review_answer", "where", offer_id=oid, event_id="one")
        self.assertEqual(
            (await self.send("review_answer", "where", offer_id=oid, event_id="one"))[
                "id"
            ],
            job["id"],
        )
        await self.send("review_answer", "where", offer_id=oid, expected="failed")
        self.assertEqual(self.due(), [(self.now + 3 * DAY, 1, "due", None)])
        self.assertEqual(len(self.evidence()), 2)
        self.assertEqual(self.snap()["task"], "meet")
        self.assertEqual(len(self.snap()["dialogue"]), 1)
        self.assertEqual(self.snap()["lesson"]["workshop"]["answers"], [])
        self.m.invalidate(self.scope, self.evidence()[0]["seq"])
        self.r.refresh_practice(self.scope)
        self.assertEqual(self.due(), [(initial, 0, "due", None)])
        self.assertEqual(self.coach()["plan"]["examples"], 1)
        self.m.invalidate(self.scope, self.evidence()[0]["seq"])
        self.r.refresh_practice(self.scope)
        self.assertFalse(self.due())
        self.assertEqual(self.coach()["plan"]["examples"], 0)

    async def test_review_skip_expiry_goal_and_restart(self):
        self.prefs()
        self.seed()
        original = self.due()
        for locked in ({"scenario": "A"}, {"goal": "先做指定题"}):
            await self.start(**locked)
            self.assertNotIn("offer", self.coach())
            self.stop()
        await self.start()
        first = self.coach()["offer"]["id"]
        self.advance(16)
        await self.send("offer_response", offer_id=first, response="shown")
        self.assertEqual(self.due(), original)
        self.assertNotIn("offer", self.coach())
        self.stop()
        await self.start()
        await self.respond("shown")
        await self.respond("accepted")
        self.r.pause(self.sid, "owner")
        self.assertEqual(self.due(), original)
        self.assertNotIn("review", self.coach())
        self.r.resume(self.sid, "owner")
        self.assertNotIn("offer", self.coach())
        self.stop()
        await self.start()
        await self.respond("shown")
        await self.respond("dismissed")
        self.assertEqual(self.due(), [(self.now + DAY, 0, "snoozed", None)])
        self.assertEqual(len(self.evidence()), 1)
        self.stop()
        await self.start()
        self.assertNotIn("offer", self.coach())
        self.stop()
        self.advance(DAY)
        await self.start()
        await self.respond("shown")
        await self.respond("accepted")
        await self.send("review_answer", "when", offer_id=self.coach()["offer"]["id"])
        self.assertEqual(self.due(), [(self.now + DAY, 0, "due", None)])
        self.assertEqual(self.evidence()[0]["result"], "independent_incorrect")
        self.assertEqual(self.snap()["task"], "meet")

    async def test_interrupted_review_releases_lease_at_boot(self):
        self.prefs()
        self.seed()
        original = self.due()
        await self.start()
        await self.respond("shown")
        old = self.r
        old.unschedule(self.sid)
        self.runtime()
        self.assertEqual(self.state()["status"], "paused")
        self.assertNotIn("offer", self.coach())
        self.assertEqual(self.due(), original)
        await old.shutdown()
        self.r.resume(self.sid, "owner")
        self.assertNotIn("offer", self.coach())
        self.stop()
        await self.start()
        self.assertIn("offer", self.coach())
        await self.send("timer")
        self.assertEqual(self.state()["status"], "paused")
        self.assertEqual(self.due(), original)

    async def test_invalidation_and_erasure_cannot_restore_live_drill(self):
        self.prefs()
        self.seed()
        await self.start()
        await self.respond("shown")
        await self.respond("accepted")
        oid = self.coach()["offer"]["id"]
        self.m.invalidate(self.scope, self.evidence()[0]["seq"])
        self.r.refresh_practice(self.scope)
        self.assertNotIn("review", self.coach())
        await self.send("review_answer", "where", offer_id=oid, expected="failed")
        self.assertFalse(self.evidence())
        self.r.pause(self.sid, "owner")
        self.r.memory.forget("owner", "person")
        self.assertNotIn("coach", self.snap())
        self.assertEqual(self.query("SELECT count(*) FROM coach_offer"), [(0,)])
        self.r.resume(self.sid, "owner")
        self.assertFalse(self.coach()["proactive"])
        self.assertEqual(self.coach()["plan"]["examples"], 0)

    async def test_rollback_is_atomic_with_session_and_trace(self):
        self.prefs()
        self.seed()
        await self.start()
        await self.respond("shown")
        await self.respond("accepted")
        old = self.state()
        reservation = self.due()
        with patch.object(
            self.r.context, "serialize", side_effect=ValueError("oversized")
        ):
            await self.send(
                "review_answer",
                "where",
                offer_id=self.coach()["offer"]["id"],
                expected="failed",
            )
        self.assertEqual(self.state(), old)
        self.assertEqual(self.due(), reservation)
        self.assertEqual(len(self.evidence()), 1)
        self.assertFalse(
            self.query("SELECT seq FROM agent_trace WHERE kind='learning.updated'")
        )
        await self.send("review_answer", "where", offer_id=self.coach()["offer"]["id"])
        self.assertEqual(len(self.evidence()), 2)
        self.assertEqual(
            len(
                self.query("SELECT seq FROM agent_trace WHERE kind='learning.updated'")
            ),
            1,
        )

    async def test_timing_uses_first_input_and_omits_interrupted_tasks(self):
        self.prefs()
        await self.start(scenario="A")
        for i, (latency, card) in enumerate(
            zip((12, 13, 14, 18, 29), course.cards("A"), strict=False)
        ):
            self.advance(latency)
            if i == 1:
                await self.send("activity", activity="editing_start")
                self.advance(9)
                await self.send("activity", activity="editing_end")
            if i == 2:
                await self.send("speech_start")
                self.advance(12)
                await self.send("speech_end")
            await self.send("text", card.example)
        self.assertEqual(self.coach()["wait_seconds"], 24)
        await self.send("activity", activity="hidden")
        self.advance(12)
        await self.send("activity", activity="foreground")
        await self.send("text", course.cards("A")[5].example)
        with transaction() as c:
            self.assertEqual(
                response_times(c, self.scope, self.now), [12, 13, 14, 18, 29]
            )
        self.stop()
        await self.start()
        self.assertEqual(self.coach()["next_check_at"], self.now + 24)
        self.advance(23)
        await self.send("speech_start")
        self.advance(1)
        await self.send("silence")
        self.assertNotIn("offer", self.coach())
        self.stop()
        self.advance(30 * DAY + 1)
        await self.start()
        self.assertEqual(self.coach()["wait_seconds"], 20)

    async def test_per_lesson_budget_and_complete_twenty_turn_workshop(self):
        self.prefs()
        await self.start(scenario="A", minutes=60)
        for index, card in enumerate(course.cards("A")):
            self.assertEqual(self.snap()["task"], card.key)
            if index < 4:
                self.advance(65)
                await self.send("silence")
                if index < 3:
                    await self.respond("shown")
                    await self.respond("accepted")
                else:
                    self.assertNotIn("offer", self.coach())
            target = course.target(self.snap()["lesson"], card.key)
            if target:
                await self.send("point", pointing=target)
            await self.send("text", card.example)
        self.assertEqual(self.state()["status"], "completed")
        self.assertEqual(self.coach()["shown_count"], 3)
        self.assertEqual(len(self.snap()["lesson"]["workshop"]["answers"]), 20)
        self.assertEqual(len(self.evidence()), 8)
        self.assertFalse(self.r.timers.get(self.sid))

    async def test_teacher_override_and_transferred_mastery(self):
        self.seed(number=5, result="independent_correct")
        await self.start()
        self.assertEqual(self.coach()["plan"]["strategy"], "recall")
        await self.send("help")
        self.assertEqual(
            self.coach()["hint"], self.snap()["lesson"]["workshop"]["goal"]
        )
        self.stop()
        await self.start(difficulty="easy")
        self.assertEqual(self.coach()["plan"]["reason"], "teacher_easy")
        await self.send("help")
        self.assertIn("Welcome", self.coach()["hint"])
