"""Real I/O is always patched. Exercise receipts, late events and adapter boundaries."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from fastapi import HTTPException

from app.agent import api
from app.agent.adapters import MockRobotAdapter, WukongRobotAdapter
from app.agent.store import transaction
from tests.test_classroom_catalog import ClassroomCase


class Dispatch(ClassroomCase):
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
        self.robot.return_value = {"face": "completed", "directiveId": "previous"}
        self.assertEqual(self.face()["status"], "unconfirmed")
        self.turn("help")

        async def late(_, directive):
            with transaction() as c:
                c.execute(
                    "UPDATE agent_session SET version=version+1 WHERE id=?",
                    (directive["sessionId"],),
                )
            return {"face": "completed"}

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


class Adapter(unittest.IsolatedAsyncioTestCase):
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
