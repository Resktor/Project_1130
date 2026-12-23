import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.main import app
from app import usb_robot


class BatteryTest(unittest.TestCase):
    @patch("app.usb_robot.paired_serial", return_value="paired")
    @patch("app.usb_robot.run")
    def test_reading(self, run, serial):
        client = TestClient(app, headers={"X-Classroom": "social"})
        for raw, expected in [
            ("status: 2\n  level: 198\n  scale: 200", {"percent": 99, "charging": True}),
            ("level: 0\nscale: 100\nstatus: 3", {"percent": 0, "charging": False}),
            ("level: 102\nscale: 100", None),
            ("level: 0\nscale: 0", None),
            ("present: false\nlevel: 90\nscale: 100", None),
            ("unavailable", None),
        ]:
            run.return_value = raw
            self.assertEqual(client.get("/api/social/battery").json()["battery"], expected)
        run.assert_called_with(usb_robot.adb, "-s", "paired", "shell", "dumpsys", "battery")
        run.side_effect = OSError()
        self.assertIsNone(usb_robot.battery())
        serial.return_value = None
        run.reset_mock()
        self.assertIsNone(usb_robot.battery())
        run.assert_not_called()

    def test_foreign_request(self):
        self.assertEqual(TestClient(app).get("/api/social/battery").status_code, 403)
