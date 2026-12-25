"""Real I/O is always patched. Exercise receipts, late events and adapter boundaries."""

import asyncio
import concurrent.futures
import json
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi import HTTPException

from app.agent import api, create_runtime
from app.agent.adapters import (
    FutureRobotAdapter,
    MockRobotAdapter,
    WukongRobotAdapter,
    preview,
)
from app.agent.store import transaction
from tests.test_classroom_catalog import SPEAK, URL, ClassroomCase, app


class Dispatch(ClassroomCase):
    def test_missing_and_malformed_channels_leave_the_text_task_usable(self):
        self.service.close()
        device = MockRobotAdapter(
            {
                "expression": {"status": "completed", "action": "speak"},
                "gesture": NotImplementedError("missing"),
            }
        )
        self.enterContext(
            patch(
                "app.main.create_runtime",
                lambda: create_runtime(device_factory=lambda sid: device),
            )
        )
        self.connect()
        self.start()
        self.assertIn("屏幕", self.lesson["robot"]["error"])
        self.assertCountEqual(device.calls, ["speak", "expression", "gesture"])
        self.correct()
        self.assertEqual(self.lesson["outcome"], "independent")
        self.assertEqual(self.lesson["learning"]["attempts"], 1)
        self.robot.assert_not_called()

    def face(self, status=200):
        r = self.client.post(
            self.url + "/robot",
            headers={"x-classroom": "speaking"},
            json={"version": self.lesson["version"], "channel": "face"},
        )
        self.assertEqual(r.status_code, status, r.text)
        return r.json()

    def test_exception_and_restart_are_terminal_without_resend(self):
        self.start()
        self.robot.side_effect = ConnectionError("private adapter response")
        self.assertEqual(self.face()["status"], "unconfirmed")
        self.face(409)
        self.robot.assert_awaited_once()
        with transaction() as c:
            self.assertEqual(
                c.execute("SELECT status FROM course_dispatch").fetchone()[0],
                "unconfirmed",
            )
            detail = c.execute(
                "SELECT detail FROM agent_trace WHERE kind='robot.receipt'"
            ).fetchone()[0]
            self.assertNotIn("private", detail)
            self.assertEqual(json.loads(detail)["status"], "unconfirmed")
            c.execute("UPDATE course_dispatch SET status='claimed'")
        self.service.close()
        self.connect()
        with transaction() as c:
            self.assertEqual(
                c.execute("SELECT status FROM course_dispatch").fetchone()[0],
                "unconfirmed",
            )
        self.robot.assert_not_called()
        self.lesson = self.client.get(self.url).json()
        self.turn("resume")
        self.correct()
        self.assertEqual(self.lesson["outcome"], "independent")

    def test_late_and_mismatched_receipts(self):
        self.start()
        self.robot.side_effect = None
        self.robot.return_value = {"face": "completed"}
        self.assertEqual(self.face()["status"], "unconfirmed")
        self.face(409)
        self.turn("repeat")
        self.robot.return_value = {"face": "completed", "directiveId": "previous"}
        self.assertEqual(self.face()["status"], "unconfirmed")
        self.turn("help")

        async def late(_, directive):
            with transaction() as c:
                c.execute(
                    "UPDATE agent_session SET version=version+1 WHERE id=?",
                    (directive["sessionId"],),
                )
            return {"face": "completed", "directiveId": directive["directiveId"]}

        self.robot.side_effect = late
        self.assertEqual(self.face()["status"], "unconfirmed")
        with transaction() as c:
            record = c.execute(
                "SELECT detail FROM agent_trace WHERE kind='robot.receipt' ORDER BY seq DESC LIMIT 1"
            ).fetchone()
            self.assertTrue(json.loads(record[0])["late"])
            self.assertEqual(
                c.execute(
                    "SELECT count(*) FROM course_evidence WHERE outcome='failed'"
                ).fetchone()[0],
                0,
            )

    def test_receipt_after_chapter_erasure_cannot_recreate_a_trace(self):
        self.start()
        sid = self.lesson["id"]
        entered, release = threading.Event(), threading.Event()

        async def delayed(_, directive):
            entered.set()
            self.assertTrue(await asyncio.to_thread(release.wait, 7))
            return {"directiveId": directive["directiveId"], "face": "completed"}

        self.robot.side_effect = delayed
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            response = pool.submit(self.face)
            try:
                self.assertTrue(entered.wait(5))
                self.turn("stop")
                addr = URL + "/memory/" + SPEAK
                clear = self.client.post(
                    addr + "/clear",
                    json={
                        "scope": "chapter",
                        "password": self.password,
                        "revision": self.client.get(addr).json()["revision"],
                    },
                )
                self.assertEqual(clear.status_code, 200, clear.text)
                self.assertEqual(self.client.get(self.url).status_code, 404)
            finally:
                release.set()
            self.assertEqual(response.result(timeout=8)["status"], "unconfirmed")
        self.robot.assert_awaited_once()
        app.state.runtime.trace(sid, "tool.cancelled", {})
        with transaction() as c:
            for table in (
                "agent_trace",
                "course_dispatch",
                "course_capture",
                "agent_job",
            ):
                self.assertFalse(
                    c.execute(f"SELECT 1 FROM {table} WHERE sid=?", (sid,)).fetchone(),
                    table,
                )


class Adapter(unittest.IsolatedAsyncioTestCase):
    async def test_future_preview_maps_only_declared_channels_and_cues(self):
        device = FutureRobotAdapter(
            "desk", expressions={"grin": "led_smile"}, speech=False
        )
        self.assertEqual((await preview(device, "get_state", {}))["name"], "desk")
        capabilities = await preview(device, "get_capabilities", {})
        self.assertNotIn("speak", capabilities["capabilities"])
        self.assertEqual(capabilities["cues"]["expression"], ["grin"])
        result = await preview(device, "expression", {"name": "grin"})
        self.assertEqual(
            (result["mode"], result["preview_clip"]), ("simulated", "led_smile")
        )
        with self.assertRaises(NotImplementedError):
            await preview(device, "gesture", {"name": "step"})
        with self.assertRaises(ValueError):
            FutureRobotAdapter("desk", gestures={"nod": 45})
        for reply in (
            {"mode": "physical", "status": "completed"},
            {"status": "completed", "action": "motion"},
            {},
        ):
            with self.assertRaises(ConnectionError):
                await preview(MockRobotAdapter({"speak": reply}), "speak", {})

    async def test_protocol_only_and_physical_boundary(self):
        class Minimal:
            __slots__ = ()
            simulated = True

            async def execute(self, name, params):
                if name == "get_state":
                    return {"name": "minimal", "connected": True}
                if name == "get_capabilities":
                    return {"capabilities": ["get_state"]}
                raise NotImplementedError(name)

        a = Mock()
        a.r.device.return_value = Minimal()
        self.assertEqual((await api.device("one", a))["name"], "minimal")
        self.assertEqual(
            (await api.capabilities("one", a))["capabilities"], ["get_state"]
        )
        for receipt in ({"status": "completed"}, {"connected": "false"}):
            with self.subTest(receipt=receipt):
                a.r.device.return_value = MockRobotAdapter({"get_state": receipt})
                with self.assertRaises(HTTPException) as unavailable:
                    await api.device("one", a)
                self.assertEqual(unavailable.exception.status_code, 503)
        a.r.device.return_value = Minimal()
        request = SimpleNamespace(url=SimpleNamespace(path="/devices/one/disconnect"))
        with self.assertRaises(HTTPException) as error:
            await api.connection("one", a, request)
        self.assertEqual(error.exception.status_code, 409)
        a.r.device.return_value = WukongRobotAdapter()
        with self.assertRaises(HTTPException) as error:
            await api.connection("one", a, request)
        self.assertEqual(error.exception.status_code, 403)
        a.r.device.return_value = MockRobotAdapter({})
        self.assertFalse((await api.connection("one", a, request))["connected"])
        self.assertFalse((await api.device("one", a))["connected"])
