"""Exercise the authenticated textbook path with a disposable DB and no real I/O."""

import json
import secrets
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

import check_textbooks
from app import classroom_auth, db, kb_service, llm_service, speaking_workshop, transfer
from app.agent.protocol import uid
from app.agent.skills.adaptive import (
    curriculum,
    generator,
    materials,
    planner,
    syllabus,
)
from app.agent.skills.adaptive.mandatory import textbook_task
from app.agent.store import transaction
from app.main import app

URL = "/api/classroom"
BOOK = "campus-english"
ORIGIN = "http://127.0.0.1:5173"
HEADERS = {"x-classroom": "learning", "origin": ORIGIN}
SPEAK = "unit-speaking-welcome"
LISTEN = "unit-1"
WRITE = "unit-3"


class Materials(unittest.TestCase):
    def test_local_assets_and_limits_of_the_inventory(self):
        report = check_textbooks.audit()
        self.assertFalse(report["full_book_verified"])
        self.assertEqual(report["required_count"], 43)
        first, second, third = report["chapters"]
        self.assertEqual(first["timed_sentences"], 16)
        self.assertEqual(first["audio_index"], 32)
        self.assertEqual(first["video_replaced_by_audio"], ["ov-q1", "ov-q2"])
        self.assertEqual(second["scenarios"], ["A", "B"])
        self.assertEqual(third["review_step"], "finish")
        self.assertNotIn("finish", third["required_ids"])
        with self.assertRaises(ValueError):
            check_textbooks.audio("https://example.org/file.mp3")
        broken = json.loads(json.dumps(kb_service.load_kb(LISTEN)))
        broken["lessons"][0]["sentences"][-1]["endMs"] += 1000
        with self.assertRaisesRegex(ValueError, "Invalid clip"):
            check_textbooks.listening(broken)

    def test_generated_context_cannot_supply_the_textbook_answer(self):
        item = textbook_task("listening", kb_service.load_kb(LISTEN), "ov-q1", {}, {})
        for leak in [
            "选 A。",
            "这道题选项A。",
            "请选太空旅行。",
            "Choose A.",
            "Space travel.",
        ]:
            draft = generator.Draft(
                scene="Imagine your group is discussing a story.",
                prompt="听录音时注意主题。",
                nudge="可以再想一想。" + leak,
            )
            with self.subTest(leak=leak), self.assertRaises(ValueError):
                generator.apply_draft(item, draft, "listening", "normal")

    def test_a_scenario_change_only_counts_if_the_task_changed(self):
        book = syllabus.pin(dict(kb_service.load_kb(SPEAK)), "speaking")

        def get(key, scenario):
            return textbook_task(
                "speaking", book, key, {"interest": "arts"}, {"scenario": scenario}
            )

        first = get("meet", "A")
        self.assertEqual(first.item, get("meet", "B").item)
        self.assertNotEqual(get("detour", "A").item, get("detour", "B").item)
        for answer in ["Where is my book?", "When are you leaving?", "Where?"]:
            self.assertFalse(curriculum.assess(first, "normal", answer).passed)
        for answer in [
            "Where are you going?",
            "Which building are you looking for?",
            "What's your destination?",
        ]:
            self.assertTrue(curriculum.assess(first, "normal", answer).passed)

    def test_required_content_and_answers_are_the_originals(self):
        for unit, track in [
            (LISTEN, "listening"),
            (SPEAK, "speaking"),
            (WRITE, "writing"),
        ]:
            book = syllabus.pin(dict(kb_service.load_kb(unit)), track)
            for scenario in list(book.get("cards", {})) or [None]:
                baseline = syllabus.required(book, track, scenario)
                self.assertEqual(
                    len(baseline), {LISTEN: 11, SPEAK: 20, WRITE: 12}[unit]
                )
                for i, step in enumerate(baseline):
                    with self.subTest(unit=unit, scenario=scenario, step=step["id"]):
                        item = textbook_task(
                            track,
                            book,
                            step["id"],
                            {"interest": "sports"},
                            {"scenario": scenario},
                        )
                        if track == "listening":
                            q = book["quizBank"][i]
                            self.assertEqual(
                                (step["id"], item.passage, item.question),
                                (q["id"], q["promptEn"], q["promptZh"]),
                            )
                            self.assertTrue(
                                (
                                    Path(__file__).resolve().parents[2]
                                    / "frontend/public"
                                    / item.audio["url"].lstrip("/")
                                ).is_file()
                            )
                        if track == "speaking":
                            card = speaking_workshop.cards(scenario)[i]
                            self.assertEqual(
                                (step["id"], item.passage, item.question),
                                (card.key, card.line, card.goal),
                            )
                        if track == "writing":
                            self.assertEqual(
                                step["target"], book["knowledgeGraph"][i]["id"]
                            )
                        grade = curriculum.assess(
                            item, "normal", item.example, item.facts.get("point")
                        )
                        self.assertTrue(grade.passed, (step, grade))
                        self.assertNotIn("example", item.public())
                        self.assertNotIn("item", item.public())

    def test_supplementary_bank_covers_every_target_and_avoids_immediate_repeats(self):
        for unit, track in [
            (LISTEN, "listening"),
            (SPEAK, "speaking"),
            (WRITE, "writing"),
        ]:
            book = syllabus.pin(dict(kb_service.load_kb(unit)), track)
            for key in {row["target"] for row in syllabus.required(book, track, "A")}:
                for interest in materials.INTERESTS:
                    recent = []
                    for level in ("easy", "normal", "hard"):
                        plan = planner.Plan(key, level, "")
                        item = materials.supplement(
                            track, book, plan, {"interest": interest}, recent
                        )
                        self.assertFalse(item.shows_answer_clue(), (key, item.item))
                        if (
                            level == "easy"
                            and item.facts.get("gap_fill")
                            and item.audio
                        ):
                            self.assertNotIn("首字母", item.question)
                            self.assertIn("首字母", item.hint)
                        self.assertTrue(
                            curriculum.assess(item, level, item.example).passed,
                            (key, item.example),
                        )
                        if recent:
                            self.assertNotEqual(item.item, recent[-1], key)
                        recent.append(item.item)

    def test_same_concept_different_errors_and_no_early_retirement(self):
        book = syllabus.pin(dict(kb_service.load_kb(SPEAK)), "speaking")
        profile = {}
        for step, answer in [
            ("time", "Glass Hall is ten meters faster."),
            ("distance", "Glass Hall is forty seconds longer."),
        ]:
            item = textbook_task(
                "speaking", book, step, {"interest": "arts"}, {"scenario": "A"}
            )
            grade = curriculum.assess(item, "normal", answer)
            self.assertFalse(grade.passed)
            self.assertEqual(grade.issue, "wrong_unit")
            planner.learn(
                profile,
                {
                    "target": item.target,
                    "item": item.item,
                    "outcome": "miss",
                    "issue": grade.issue,
                },
                "one",
            )
        points = profile["targets"]["units"]["points"]
        self.assertTrue(points["distance"]["priority"])
        self.assertTrue(points["time"]["priority"])
        for outcome, sid, variant in [
            ("assisted", "one", "gap_seconds"),
            ("independent", "two", "gap_seconds"),
            ("independent", "two", "practice:units:seconds:H:20:40"),
            ("independent", "three", "gap_seconds"),
            ("independent", "three", "practice:units:seconds:H:20:40"),
        ]:
            planner.learn(
                profile,
                {
                    "target": "units",
                    "item": variant,
                    "outcome": outcome,
                    "issue": "quantity",
                },
                sid,
            )
            self.assertTrue(points["distance"]["priority"])
            self.assertEqual(
                points["time"]["mastered"],
                sid == "three" and variant.startswith("practice"),
            )
        self.assertFalse(points["time"]["priority"])


class ClassroomCase(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = directory / "student.db"
        self.enterContext(patch.object(db, "DEFAULT_DB_PATH", self.path))
        self.enterContext(patch.object(transfer, "start"))
        self.enterContext(patch.object(transfer, "stop"))
        self.provider = self.enterContext(
            patch.object(llm_service, "call_chat_completion", new_callable=AsyncMock)
        )
        self.provider.side_effect = AssertionError("unexpected external request")
        self.password = secrets.token_urlsafe(24)
        self.credentials = {"alias": "英语小树", "password": self.password}
        self.connect(register=True)

    def connect(self, register=False):
        self.service = self.enterContext(ExitStack())
        self.client = self.service.enter_context(
            TestClient(app, base_url=ORIGIN, headers=HEADERS)
        )
        self.robot = self.service.enter_context(
            patch.object(
                app.state.runtime.classroom, "dispatch", new_callable=AsyncMock
            )
        )
        self.robot.side_effect = AssertionError("unexpected hardware dispatch")
        self.login(register=register)

    def login(self, register=False):
        r = self.client.post(
            URL + ("/register" if register else "/login"), json=self.credentials
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r

    def chapters(self):
        return self.client.get(URL + "/courses").json()["books"][0]["chapters"]

    def start(self, unit=SPEAK, model=None, **options):
        r = self.client.post(
            URL + "/lessons",
            json={"course": {"book": BOOK, "unit": unit, **options}, **(model or {})},
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.lesson = r.json()
        self.url = URL + "/lessons/" + self.lesson["id"]
        return self.lesson

    def turn(self, action, answer="", *, expected=200, **values):
        data = {
            "event_id": uid(),
            "version": self.lesson["version"],
            "action": action,
            "answer": answer,
            **values,
        }
        r = self.client.post(self.url + "/turns", json=data)
        self.assertEqual(r.status_code, expected, r.text[:250])
        if expected == 200:
            self.lesson = r.json()
        return self.lesson

    def snap(self):
        with transaction() as c:
            return json.loads(
                c.execute(
                    "SELECT snapshot FROM agent_session WHERE id=?",
                    (self.lesson["id"],),
                ).fetchone()[0]
            )

    def correct(self):
        item = self.snap()["exercise"]
        return self.turn("answer", item["example"], pointing=item["facts"].get("point"))

    def complete(self, assist=False):
        seen = []
        for i in range(self.lesson["mandatory_total"] + planner.MAX_EXTRA):
            key = self.lesson["required_id"]
            if key:
                seen.append(key)
            if assist:
                self.turn("help")
            self.correct()
            self.assertTrue(self.lesson["graded"], (key, self.lesson["feedback"]))
            self.assertEqual(
                self.lesson["outcome"], "assisted" if assist else "independent"
            )
            if self.lesson["status"] == "completed":
                return seen
            self.turn("next")
        self.fail("unbounded practice")


class Classroom(ClassroomCase):
    def test_full_textbook_every_time_no_removal_or_user_selected_count(self):
        self.assertEqual([c["required_count"] for c in self.chapters()], [11, 20, 12])
        rejected = self.client.post(
            URL + "/lessons",
            json={"course": {"book": BOOK, "unit": SPEAK, "rounds": 3}},
        )
        self.assertEqual(rejected.status_code, 422)
        for unit, total in [(LISTEN, 11), (SPEAK, 20), (WRITE, 12)]:
            self.start(unit)
            self.assertEqual(self.lesson["total"], total)
            self.turn("skip", expected=409)
            self.turn("change", expected=409)
            expected = [r["id"] for r in self.snap()["syllabus"]]
            order = self.complete()
            self.assertEqual(order, expected)
            self.assertEqual(self.lesson["mandatory_done"], total)
            self.assertEqual(self.lesson["extra_total"], 0)
            if unit == WRITE:
                self.assertIn("college students", self.lesson["essay"])
            self.start(unit)
            self.assertEqual(self.complete(assist=True), expected)
            self.assertGreater(self.lesson["extra_total"], 0)
            self.assertLessEqual(self.lesson["extra_total"], planner.MAX_EXTRA)
            self.assertEqual(self.lesson["mandatory_done"], total)
            self.assertEqual(
                len(self.lesson["rounds"]), total + self.lesson["extra_total"]
            )
            self.assertEqual(self.lesson["status"], "completed")
        self.provider.assert_not_called()
        self.robot.assert_not_called()

    def test_repeat_errors_add_practice_then_resume_exact_next_task(self):
        self.start(interest="sports")
        self.turn("answer", "When will you arrive?")
        self.assertEqual(self.lesson["mandatory_done"], 0)
        self.turn("answer", "When do you leave?")
        self.assertEqual(self.lesson["learning"]["priorities"], ["询问目的地"])
        self.assertEqual(self.lesson["total"], 21)
        self.turn("next")
        self.assertIsNone(self.lesson["required_id"])
        self.assertEqual(self.lesson["mandatory_done"], 1)
        saved = self.chapters()[1]["session"]
        self.assertEqual((saved["mandatory_done"], saved["mandatory_total"]), (1, 20))
        self.assertEqual(saved["extra_total"], 1)
        before = self.lesson["exercise"]["passage"]
        self.turn("change")
        self.assertNotEqual(before, self.lesson["exercise"]["passage"])
        self.turn("skip")
        self.turn("next")
        self.assertEqual(self.lesson["required_id"], "access")
        self.assertEqual(self.lesson["learning"]["attempts"], 1)
        self.assertEqual(len(self.complete()), 19)
        self.start()
        self.assertEqual(self.lesson["mandatory_total"], 20)
        self.assertEqual(self.lesson["extra_total"], 1)
        self.correct()
        self.turn("next")
        self.assertIsNone(self.lesson["required_id"])
        self.assertIn("多次出错", self.lesson["reason"])

    def test_restart_preserves_a_cross_task_priority_after_evidence_expiry(self):
        self.start()
        label = "距离差与远近"
        for _ in range(8):
            self.correct()
            self.turn("next")
        self.assertEqual(self.lesson["required_id"], "time")
        self.turn("answer", "Glass Hall is ten meters faster.")
        self.assertNotIn(label, self.lesson["learning"]["priorities"])
        self.correct()
        self.turn("next")
        self.turn("skip")
        self.turn("next")
        self.assertEqual(self.lesson["required_id"], "distance")
        self.turn("answer", "Glass Hall is forty seconds longer.")
        self.assertIn(label, self.lesson["learning"]["priorities"])
        task = self.lesson["task"]
        self.service.close()
        with transaction() as c:
            rows = c.execute(
                """SELECT instance, issue FROM course_evidence
                   WHERE target='units' AND outcome='miss'"""
            ).fetchall()
            self.assertEqual(len({row["instance"] for row in rows}), 2)
            self.assertEqual({row["issue"] for row in rows}, {"wrong_unit"})
            c.execute("UPDATE course_evidence SET created=0")
        self.connect()
        with transaction() as c:
            self.assertEqual(
                c.execute("SELECT count(*) FROM course_evidence").fetchone()[0], 0
            )
        chapter = self.chapters()[1]
        self.assertEqual(chapter["session"]["status"], "paused")
        self.assertEqual(chapter["session"]["mandatory_done"], 9)
        self.assertIn(label, chapter["memory"]["priorities"])
        self.lesson = self.client.get(self.url).json()
        self.turn("resume")
        self.assertEqual(self.lesson["task"], task)
        self.assertEqual(self.lesson["attempts"], 1)
        self.turn("help")
        self.correct()
        self.assertEqual(self.lesson["outcome"], "assisted")
        self.assertIn(label, self.lesson["learning"]["priorities"])
        self.turn("next")
        self.assertIsNone(self.lesson["required_id"])
        self.complete()
        self.assertIn(label, self.lesson["learning"]["priorities"])
        self.start()
        self.assertEqual(self.lesson["extra_total"], 2)
        self.assertIn(label, self.lesson["learning"]["priorities"])
        for _ in range(8):
            self.correct()
            self.turn("next")
        self.assertEqual(self.lesson["required_id"], "time")
        self.correct()
        self.assertIn(label, self.lesson["learning"]["priorities"])
        self.turn("next")
        if self.lesson["required_id"] is None:
            self.correct()
            self.turn("next")
        self.assertEqual(self.lesson["required_id"], "distance")
        self.assertEqual(len(self.complete()), 11)
        self.assertIn(label, self.lesson["learning"]["mastered"])
        self.assertNotIn(label, self.lesson["learning"]["priorities"])
        self.start()
        self.assertNotIn(label, self.lesson["learning"]["priorities"])
        self.assertEqual(self.lesson["mandatory_total"], 20)
        self.provider.assert_not_called()
        self.robot.assert_not_called()

    def test_review_is_read_only_and_visible_only_to_its_owner(self):
        self.start(WRITE)
        self.complete()
        sid = self.lesson["id"]
        self.assertEqual(self.chapters()[2]["review_id"], sid)
        original = self.client.get(self.url).json()
        self.turn("next", expected=409)
        self.assertEqual(self.client.get(self.url).json(), original)
        self.start(WRITE)
        chapter = self.chapters()[2]
        self.assertEqual(chapter["review_id"], sid)
        self.assertEqual(chapter["memory"]["attempts"], 12)
        self.assertEqual(chapter["session"]["mandatory_done"], 0)
        other = {**self.credentials, "alias": "另一位同学"}
        self.assertEqual(
            self.client.post(URL + "/register", json=other).status_code, 200
        )
        self.assertIsNone(self.chapters()[2]["review_id"])
        self.assertEqual(self.client.get(f"{URL}/lessons/{sid}").status_code, 404)

    def test_no_leakage_and_bad_inputs_do_not_count(self):
        item = self.start(LISTEN)["exercise"]
        for name in (
            "hint",
            "answerKey",
            "item",
            "example",
            "facts",
            "explanationZh",
            "forbiddenTokens",
        ):
            self.assertNotIn(name, item)
        self.turn("answer", "X", expected=422)
        self.turn("answer", "A", pointing="T", expected=422)
        self.turn("ask", "这题要做什么？")
        self.assertFalse(self.lesson["assisted"])
        self.assertEqual(self.lesson["attempts"], 0)
        self.turn("ask", "我不懂，给个提示。")
        self.assertTrue(self.lesson["assisted"])
        self.correct()
        self.assertEqual(self.lesson["outcome"], "assisted")
        self.assertEqual(self.lesson["learning"]["attempts"], 1)
        self.assertEqual(self.snap()["dialogue"], [])

    def test_sign_in_is_server_scoped_and_revocable(self):
        token = self.client.cookies.get(classroom_auth.COOKIE)
        self.assertTrue(token)
        self.start()
        self.turn("answer", "Where are you going?")
        lesson = self.url
        self.assertEqual(self.client.post(URL + "/logout").status_code, 200)
        self.assertEqual(self.client.get(URL + "/me").json(), {"alias": None})
        self.assertEqual(
            self.client.get(
                lesson, headers={"cookie": classroom_auth.COOKIE + "=" + token}
            ).status_code,
            401,
        )
        self.assertEqual(
            self.client.get(
                URL + "/courses", headers={"X-Learning-Device": "0" * 64}
            ).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(
                URL + "/login",
                json={"alias": self.credentials["alias"], "password": uid()},
            ).status_code,
            401,
        )
        other = {**self.credentials, "alias": "另一个学生"}
        r = self.client.post(URL + "/register", json=other)
        self.assertEqual(r.status_code, 200)
        self.assertIn("HttpOnly", r.headers["set-cookie"])
        self.assertIn("samesite=strict", r.headers["set-cookie"].lower())
        self.assertEqual(self.client.get(lesson).status_code, 404)
        self.turn("pause", expected=404)
        self.assertEqual(self.chapters()[1]["memory"]["attempts"], 0)
        self.login()
        self.assertEqual(self.client.get(lesson).json()["task"], self.lesson["task"])
        self.assertEqual(self.chapters()[1]["memory"]["attempts"], 1)
        self.assertNotIn(self.password.encode(), self.path.read_bytes())
        self.assertNotIn(token.encode(), self.path.read_bytes())

    def test_no_cross_origin_requests_or_secrets_in_validation_responses(self):
        for headers in [
            {"origin": "https://example.org"},
            {"x-classroom": "invalid"},
            {"sec-fetch-site": "cross-site"},
        ]:
            self.assertEqual(
                self.client.get(URL + "/me", headers=headers).status_code, 403
            )
            self.assertEqual(
                self.client.post(URL + "/logout", headers=headers).status_code, 403
            )
        for path, data in [
            ("/register", {**self.credentials, "alias": "!"}),
            ("/lessons", {"connection": {"apiKey": self.password}}),
        ]:
            r = self.client.post(URL + path, json=data)
            self.assertEqual(r.status_code, 422)
            self.assertNotIn(self.password, r.text)
        self.assertEqual(
            self.client.get(URL + "/me").headers["cache-control"], "no-store"
        )

    def test_login_expiry_rotation_and_rate_limit(self):
        previous = self.client.cookies.get(classroom_auth.COOKIE)
        self.credentials["remember"] = False
        r = self.login()
        self.assertNotIn("max-age", r.headers["set-cookie"].lower())
        self.assertNotIn(previous, r.headers["set-cookie"])
        with transaction() as c:
            self.assertEqual(
                c.execute("SELECT COUNT(*) FROM course_login").fetchone()[0], 1
            )
            c.execute("UPDATE course_login SET expires=0")
        self.assertEqual(self.client.get(URL + "/courses").status_code, 401)
        with patch.object(classroom_auth.hashlib, "scrypt", return_value=b"invalid"):
            for _ in range(8):
                self.assertEqual(
                    self.client.post(URL + "/login", json=self.credentials).status_code,
                    401,
                )
            self.assertEqual(
                self.client.post(URL + "/login", json=self.credentials).status_code, 429
            )

    def test_same_event_stale_event_and_rollback(self):
        self.start()
        version = self.lesson["version"]
        event = uid()
        answer = "Where would you like to go?"
        with patch.object(
            app.state.runtime.context, "serialize", side_effect=RuntimeError("abort")
        ):
            self.turn("answer", answer, expected=409)
        self.assertEqual(self.client.get(self.url).json()["version"], version)
        self.assertEqual(self.chapters()[1]["memory"]["attempts"], 0)
        self.turn("answer", answer, event_id=event)
        updated = self.lesson["version"]
        self.turn("answer", answer, version=version, event_id=event)
        self.assertEqual(self.lesson["version"], updated)
        self.turn("answer", answer, version=version, expected=409)
        self.turn("answer", answer, expected=409)
        with transaction() as c:
            self.assertEqual(
                c.execute("SELECT count(*) FROM course_evidence").fetchone()[0], 1
            )
        self.assertEqual(self.chapters()[1]["memory"]["independent"], 1)
        self.turn("pause")
        self.turn("answer", answer, expected=409)
        self.turn("resume")
        self.turn("next")
        self.assertEqual(self.lesson["required_id"], "access")

    def test_shutdown_freezes_running_lesson_time_without_touching_paused_lesson(self):
        self.start(WRITE, minutes=15)
        self.turn("pause")
        paused = self.snap()
        paused_id = self.lesson["id"]
        self.start(LISTEN, minutes=15)
        self.correct()
        self.turn("next")
        task = self.lesson["task"]
        shutdown_at = self.snap()["deadline"] - 120
        with patch("time.time", return_value=shutdown_at):
            self.service.close()
        with transaction() as c:
            saved = c.execute(
                "SELECT snapshot FROM agent_session WHERE id=?", (paused_id,)
            ).fetchone()
            self.assertEqual(json.loads(saved[0]), paused)
        restart_at = shutdown_at + 110
        with patch("time.time", return_value=restart_at):
            self.connect()
            self.lesson = self.client.get(self.url).json()
            self.assertEqual(self.lesson["status"], "paused")
            self.turn("resume")
            self.assertEqual(self.lesson["task"], task)
            self.assertEqual(self.lesson["mandatory_done"], 1)
            self.assertAlmostEqual(self.snap()["deadline"] - restart_at, 120)

    def test_time_limit_pauses_in_place_without_consuming_the_answer(self):
        self.start(LISTEN)
        self.correct()
        self.turn("next")
        task = self.lesson["task"]
        with transaction() as c:
            c.execute(
                "UPDATE agent_session SET snapshot=json_set(snapshot,'$.deadline',1) WHERE id=?",
                (self.lesson["id"],),
            )
        self.correct()
        self.assertEqual(self.lesson["status"], "paused")
        self.assertEqual(self.lesson["mandatory_done"], 1)
        self.assertEqual(self.lesson["learning"]["attempts"], 1)
        self.turn("resume")
        self.assertEqual(self.lesson["task"], task)
        self.assertEqual(self.lesson["required_id"], "ov-q2")
        self.correct()
        self.assertEqual(self.lesson["mandatory_done"], 2)

    def test_pinned_book_new_revision_and_lesson_conflicts(self):
        bad = {"course": {"unit": LISTEN, "book": "unrelated"}}
        self.assertEqual(self.client.post(URL + "/lessons", json=bad).status_code, 404)
        self.start(LISTEN)
        rev = self.lesson["book_revision"]
        self.assertEqual(
            self.client.post(
                URL + "/lessons", json={"course": {"book": BOOK, "unit": LISTEN}}
            ).status_code,
            409,
        )
        self.correct()
        old = kb_service.load_kb(LISTEN)["quizBank"][1]["promptEn"]
        with transaction() as c:
            c.execute("UPDATE course_book SET current=0 WHERE unit=?", (LISTEN,))
            c.execute(
                """INSERT INTO course_book
                SELECT unit, 'new',code,track,title,description,
                   json_set(content, '$.quizBank[1].promptEn','different prompt'),1
                  FROM course_book WHERE unit=? AND revision=?""",
                (LISTEN, rev),
            )
        self.assertEqual(self.chapters()[0]["revision"], "new")
        self.turn("next")
        self.assertEqual(self.lesson["book_revision"], rev)
        self.assertEqual(self.lesson["exercise"]["passage"], old)

    def test_model_may_introduce_a_context_but_cannot_change_the_question_or_grade(
        self,
    ):
        draft = {
            "scene": "Imagine you are helping a new classmate on campus.",
            "prompt": "想一想应该先了解什么。",
            "nudge": "先弄清新生的需求。",
            "example": "",
        }
        self.provider.side_effect = None
        self.provider.return_value = (json.dumps(draft), "fixture", 0)
        key = uid()
        model = {
            "use_model": True,
            "connection": {
                "apiBaseUrl": "https://api.deepseek.com/v1",
                "model": "fixture",
                "apiKey": key,
            },
        }
        self.start(model=model, interest="arts")
        item = self.lesson["exercise"]
        self.assertEqual(item["origin"], "model")
        self.assertEqual(item["scene"], draft["scene"])
        self.assertEqual(item["question"], speaking_workshop.cards("A")[0].goal)
        self.assertNotIn("example", item)
        self.turn("answer", "Welcome dear classmate. Where are you going?")
        self.assertEqual(self.lesson["outcome"], "independent")
        self.provider.return_value = (
            json.dumps({**draft, "scene": "Glass Hall is 95 seconds faster."}),
            "fixture",
            0,
        )
        self.turn("next", **model)
        self.assertEqual(self.lesson["exercise"]["origin"], "textbook")
        self.assertTrue(self.lesson["exercise"]["notice"])
        prompt = str(self.provider.await_args.args[0])
        self.assertNotIn("dear classmate", prompt)
        self.assertNotIn(self.credentials["alias"], prompt)
        self.assertNotIn(key, prompt)
        self.assertNotIn(key.encode(), self.path.read_bytes())
        self.correct()
        self.provider.side_effect = TimeoutError("unavailable")
        self.turn("next", **model)
        self.assertEqual(self.lesson["required_id"], "priority")
        self.assertTrue(self.lesson["exercise"]["notice"])
        self.assertEqual(self.lesson["learning"]["attempts"], 2)

    def test_unknown_provider_not_contacted(self):
        self.start(
            model={
                "use_model": True,
                "connection": {
                    "apiBaseUrl": "https://example.org",
                    "model": "fixture",
                    "apiKey": uid(),
                },
            }
        )
        self.provider.assert_not_called()
        self.assertTrue(self.lesson["exercise"]["notice"])

    def test_invitation_requires_consent_and_two_dismissals_stop_prompts(self):
        with patch("app.agent.skills.adaptive.coaching.enabled", return_value=True):
            self.start(proactive=True)
            self.assertGreater(self.lesson["invite_after"], 0)
            self.turn("invite", expected=409)
            now = self.snap()["activity"]
            with patch("time.time", return_value=now + 21) as clock:
                self.turn("invite")
                self.assertTrue(self.lesson["invitation"])
                self.assertFalse(self.lesson["assisted"])
                self.turn("dismiss")
                self.assertIsNone(self.lesson["invite_after"])
                self.correct()
                self.turn("next")
                self.assertGreaterEqual(self.lesson["invite_after"], 60)
                clock.return_value = now + 82
                self.turn("invite")
                self.turn("dismiss")
                self.correct()
                self.turn("next")
                self.assertIsNone(self.lesson["invite_after"])
                self.turn("quiet_on")
                self.turn("invite", expected=409)
                self.turn("help")
                self.assertTrue(self.lesson["assisted"])
                self.assertEqual(self.lesson["learning"]["attempts"], 2)
                self.assertEqual(self.lesson["robot"]["expression"], "silent")
                data = self.client.get(URL + "/memory/" + SPEAK).json()
                self.assertEqual(data["invitations"], {"offered": 2, "dismissed": 2})
                self.assertEqual(data["review"]["help_requests"], 1)
        self.start(WRITE)
        self.assertIsNone(self.lesson["invite_after"])
        self.turn("invite", expected=409)

    def test_robot_dispatch_is_explicit_and_claimed_once_without_motion(self):
        self.start()

        def send(status, channel="face", **extra):
            r = self.client.post(
                self.url + "/robot",
                headers={"x-classroom": "speaking"},
                json={"version": self.lesson["version"], "channel": channel, **extra},
            )
            self.assertEqual(r.status_code, status, r.text)
            return r.json()

        send(403, "voice")
        send(422, motionConfirmed=True)
        self.robot.assert_not_called()

        async def respond(_, directive):
            return {
                "directiveId": directive["directiveId"],
                "face": "completed",
                "voice": "unconfirmed",
            }

        self.robot.side_effect = respond
        self.assertEqual(send(200)["status"], "completed")
        directive = self.robot.await_args.args[1]
        self.assertFalse(directive["motionConfirmed"])
        self.assertFalse(directive["allowSpeech"])
        self.assertEqual(directive["utteranceEn"], "")
        send(409)
        self.robot.assert_awaited_once()
        self.turn("quiet_on")
        send(409)
        self.turn("quiet_off")
        self.assertEqual(send(200, "voice", online_voice=True)["status"], "unconfirmed")
        send(409, "voice", online_voice=True)
        self.assertEqual(self.robot.await_count, 2)
        self.start(LISTEN)
        self.assertFalse(self.lesson["exercise"]["can_read"])
        send(403, "voice", online_voice=True)
        self.start(WRITE)
        self.assertFalse(self.lesson["exercise"]["can_read"])
        send(403, "voice", online_voice=True)
        self.assertEqual(self.robot.await_count, 2)
