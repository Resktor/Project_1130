import unittest
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient
from app import speaking_mic as mic, speaking_api
from app.main import app


class MicrophoneTest(unittest.TestCase):
    def setUp(self):
        self.state=dict(sessionVersion=3,workshop=dict(agent='deepseek'),phase='explain',
                        floorOwner='student',currentDirective=dict(status='completed'))
        self.client=TestClient(app)
        self.enterContext(patch.object(speaking_api,'lookup',return_value=self.state))
        self.usb=self.enterContext(patch.object(mic.usb_robot,'selected',return_value=None))
        self.wifi=self.enterContext(patch.object(mic.wifi_robot,'paired_connection'))
        self.conn=MagicMock()
        self.wifi.return_value.__enter__.return_value=(self.conn,{})
        self.response=self.conn.getresponse.return_value
        self.response.status=200
        self.response.getheader.side_effect={'Content-Type':'application/octet-stream','X-Audio-Format':mic.FORMAT}.get
        self.response.read.side_effect=[bytes(3200),b'']
        self.headers={'Origin':'http://127.0.0.1:5173','X-Classroom':'speaking'}

    def request(self):
        return self.client.post('/api/speaking/sessions/demo/microphone',headers=self.headers,json={'version':3,'studentId':'student'})

    def test_wifi(self):
        r=self.request()
        self.assertEqual(r.content,bytes(3200))
        self.assertEqual(r.headers['cache-control'],'no-store')
        self.assertEqual(r.headers['x-microphone'],'wukong-wifi')
        self.conn.request.assert_called_once_with('POST','/lesson-mic',b'',{})
        self.response.close.assert_called_once()
        self.assertFalse(mic.wukong_transport.device_lock.locked())

    def test_usb(self):
        self.usb.return_value=12000
        with patch.object(mic.http.client,'HTTPConnection',return_value=self.conn):
            self.assertEqual(self.request().headers['x-microphone'],'wukong-usb')
            self.wifi.assert_not_called()
            self.conn.request.assert_called_once_with('GET','/audio-stream')

    def test_reject(self):
        for delta in [dict(sessionVersion=4),dict(floorOwner='robot'),dict(completed=True),
                      dict(workshop={'agent':'deepseek','pointRequired':True}),dict(currentDirective=dict(status='running'))]:
            with patch.dict(self.state,delta):self.assertEqual(self.request().status_code,409)
        self.headers.clear()
        self.assertEqual(self.request().status_code,403)
        self.usb.assert_not_called()
        self.wifi.assert_not_called()

    def test_no_fallback(self):
        self.response.status=404
        self.assertEqual(self.request().status_code,503)
        self.assertFalse(mic.wukong_transport.device_lock.locked())
        self.response.read.assert_not_called()
