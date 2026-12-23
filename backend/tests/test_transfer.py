import tempfile, unittest, json
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import transfer as t,db
from app.main import app
from contextlib import closing

class TestTransfer(unittest.TestCase):
    def setUp(self):
        tmp=self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(db,'DEFAULT_DB_PATH',Path(tmp)/'classroom.db'))
        self.enterContext(patch.object(t,'config',Path(tmp)/'none'))
        self.enterContext(patch.object(t,'last_seen',0))
        self.api=self.enterContext(TestClient(app,headers={'Origin':'http://127.0.0.1:5173','X-Classroom':'social'}))
        self.lan=TestClient(t.lan_app('fixture'))
        self.url='/api/social/transfer/'
        self.payload=dict(attempt="abc",draft=dict(story='test',step=1,apiKey="DO_NOT_SEND",images=["abc"]))
    def test_both_directions(self):
        self.assertTrue(self.api.post(self.url+'send',json=self.payload).json()['pending'])
        incoming=dict(id='a'*32,time=100,draft={'step':2,'effect':'test2'})
        def exchange(ack=None):
            return self.lan.post('/exchange',json={'draft':incoming,'ack':ack},headers={'Authorization':'Bearer fixture'}).json()
        msg=exchange()
        self.assertNotIn('DO_NOT_SEND',str(msg))
        self.assertNotIn('images',str(msg))
        self.assertEqual(msg['draft']['draft']['story'],'test')
        self.assertEqual(msg['ack'],incoming['id'])
        self.assertIsNone(exchange(msg['draft']['id'])['draft'])
        self.assertTrue(self.api.post(self.url+'status').json()['delivered'])
        self.assertEqual(self.api.post(self.url+'preview').json()['draft']['step'],2)
        self.assertEqual(self.api.post(self.url+'resume',json={'id':'wrong'}).status_code,409)
        self.assertEqual(self.api.post(self.url+'resume',json={'id':incoming['id']}).json()['draft']['effect'],'test2')
    def test_permissions(self):
        self.assertEqual(self.lan.post('/exchange',json={}).status_code,403)
        self.assertEqual(self.lan.post('/api/social/robot/teach-start').status_code,404)
        self.assertEqual(self.api.post(self.url+'preview',headers={'Origin':'http://bad.invalid'}).status_code,403)
        self.assertEqual(self.api.post(self.url+'send',json=dict(attempt="abc",draft={'step':14})).status_code,422)
    def test_offline(self):
        self.api.post(self.url+'send',json=self.payload)
        with patch.object(t,'tablet',True),patch.object(t,'exchange_once',side_effect=OSError):
            t.config.write_text('{}')
            self.assertTrue(self.api.post(self.url+'status').json()['pending'])
        with closing(db.get_connection()) as conn:
            self.assertEqual(t.make_packet(conn)['draft']['draft']['step'],1)
