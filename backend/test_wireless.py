import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app
from app import wifi_robot,usb_robot

class Wireless(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app, headers={"X-Classroom":"social","Origin":"http://127.0.0.1:5173"})
        self.enterContext(patch.object(usb_robot,"paired_serial",return_value=None))

    def test_wifi_battery(self):
        with patch("app.social.exchange") as exchange:
            exchange.return_value = dict(percent=99,charging=True)
            self.assertEqual(self.client.get("/api/social/battery").json()["battery"],exchange.return_value)
            exchange.assert_called_once_with("/battery")
            exchange.return_value = dict(percent=102,charging=True)
            self.assertIsNone(self.client.get("/api/social/battery").json()["battery"])

    def test_wifi_frame(self):
        with patch.object(wifi_robot,"exchange",return_value=b"jpeg") as receive:
            result = self.client.post("/api/social/vision/frame")
            receive.assert_called_once_with("/frame")
            self.assertEqual(result.content,b"jpeg")
            self.assertEqual(result.headers["cache-control"],"no-store")
            self.assertEqual(result.headers["content-type"],"image/jpeg")

    def test_unauthorized_camera(self):
        with patch.object(wifi_robot,"exchange") as receive:
            res = self.client.post("/api/social/vision/frame",headers={"Origin":"https://example.org"})
            self.assertEqual(res.status_code,403)
            receive.assert_not_called()

    def test_bad_cert_sends_nothing(self):
        with patch.object(wifi_robot,"pairing",return_value=("localhost","0"*64,"test")), \
             patch.object(wifi_robot.http.client,"HTTPSConnection") as client:
            client.return_value.sock.getpeercert.return_value = b"other"
            with self.assertRaises(wifi_robot.HTTPException):
                wifi_robot.exchange("/frame")
            client.return_value.request.assert_not_called()
