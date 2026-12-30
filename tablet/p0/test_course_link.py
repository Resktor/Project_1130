"""End-to-end offline rehearsal using the packaged course and a recording transport."""
from pathlib import Path
import json, os, sys, time, unittest, threading, tempfile, shutil, zipfile, io
from types import SimpleNamespace
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE/'src/main/python'),str(HERE.parents[1]/'backend')]
from tests.test_classroom_catalog import ClassroomCase, URL, LISTEN, SPEAK, WRITE, app
from app import social,speaking_robot,wifi_robot
from app.agent.skills.adaptive import tablet_output as output
from course_link import Link,foreground
import course_player as player
from course_cues import Cue,plan

def pose():
    return dict(ok=True,armProfile='wide-v3',busy=False,blocked=False,posture='STAND',okPhase='verified',
                cachedAngles=False,lessonArmsV2=True,lessonHeadV1=True,lessonFacesV1=True,boundedPraise=True,
                nonDumpReadV1=True,officialOkV6=True,angles={**dict.fromkeys(social.JOINTS,120),'1':150,'3':89,'4':119})

class Device:
    def __init__(self):
        self.calls=[]
        self.audio=False
        self.face=threading.Event()
        self.bad=None
    def __call__(self,path,body=None):
        if path=='/health':return dict(ok=True,service='wukong-agent')
        if path=='/status':
            return dict(ok=True,actionPlaying=False,currentActionIds=[],audioPlaying=self.audio or self.bad=='busy')
        if path=='/classroom-pose':return {**pose(),'blocked':self.bad=='lock'}
        if path=='/battery': return dict(charging=self.bad=='charge',percent=58)
        if path=='/capabilities':return dict(actions=[dict(id=n,unsafe=False) for n in [*social.HEAD.values(),'011_1_1']],expressions=[dict(id=i) for i in social.EXPRESSIONS.values()])
        if path=='/play-audio':
            assert body.startswith(b'RIFF')
            self.calls.append('voice')
            self.face.clear();self.audio=True
            self.face.wait(.25)
            time.sleep(.035)
            self.audio=False
            return dict(ok=True,result='completed')
        assert path=='/command',path
        base=dict(ok=True,result='completed')
        if body.get('expressionId'):
            self.calls.append(body['expressionId']);self.face.set()
            return base
        key=body.get('gesture') or body['actionId']
        self.calls.append(key)
        if self.bad=='lost': raise TimeoutError()
        if key=='left_invite':
            return dict(**base,gesture=key,poseVerified=True,peaks={'3':129},returned={'3':89})
        if key in ('invite','hello','praise'):
            return dict(**base,gesture=key,poseVerified=True,home=150,peak=150-{'invite':36,'praise':48,'hello':64}[key],returned=150)
        return base

class Playback(ClassroomCase):
    def setUp(self):
        super().setUp()
        self.dev=Device()
        self.enterContext(patch.dict(os.environ,{'WUKONG_PAUSE_MOTION':'0'}))
        self.enterContext(patch.object(wifi_robot,'pairing',return_value=('192.168.0.2','','')))
        self.enterContext(patch.object(wifi_robot,'exchange',self.dev))
        self.enterContext(patch.object(speaking_robot,'motion_fault',threading.Event()))
        clock=SimpleNamespace(sleep=lambda d:time.sleep(.008),monotonic=time.monotonic)
        self.enterContext(patch.object(player,'time',clock))
        self.enterContext(patch.object(speaking_robot,'time',clock))
        self.folder=self.path.parent/'voices'
        voices=os.environ.get('P0_VOICES')
        if voices:
            self.folder=Path(voices)
        elif (HERE/'build/outputs/apk/debug/ClassroomP0-debug.apk').is_file():
            with zipfile.ZipFile(HERE/'build/outputs/apk/debug/ClassroomP0-debug.apk') as z,zipfile.ZipFile(io.BytesIO(z.read('assets/course.zip'))) as data:
                for name in data.namelist():
                    if name.startswith(('voices/','web/social/')):data.extract(name,self.path.parent)
        else:
            self.skipTest('Provide the offline P0 voice bank or run after assembleDebug')
        foreground.set()
        self.addCleanup(foreground.clear)
        if not hasattr(app.state,'tablet_output'):
            output.install(app,self.folder)
        self.speaker=output.Output(self.folder)
        app.state.tablet_output=self.speaker
        self.speaker.link=Link(self.speaker,output.paired_endpoint())
        self.addCleanup(setattr,self.speaker,'link',None)
        self.assertEqual(self.client.post(URL+'/output/connect',json={}).json()['state'],'ready')
    def receipt(self):
        path=URL+'/output/lessons/'+self.lesson['id']+'/receipt?version='+str(self.lesson['version'])
        for _ in range(180):
            r=self.client.get(path)
            self.assertEqual(r.status_code,200,r.text)
            if r.json()['status']!='claimed':return r.json()
            time.sleep(.015)
        self.fail('receipt timed out')
    def test_full(self):
        for unit in (LISTEN,SPEAK,WRITE):
            self.start(unit,proactive=False)
            seen=[]
            while self.lesson['status']!='completed':
                d=self.lesson
                r=self.receipt()
                detail=r.get('course',{})
                print(unit,d['number'],d['required_id'],d.get('graded'),r['status'],r.get('voice'),detail.get('expression'),detail.get('planned'),detail.get('reason'),flush=True)
                if not d.get('graded'):
                    if d.get('required_id'):seen.append(d['required_id'])
                    self.assertEqual(r['status'],'completed',r)
                    self.assertEqual(r['voice'],'completed')
                    self.correct()
                else:
                    if unit!=SPEAK or d['number']==20:
                        self.assertEqual(r['status'],'completed',r)
                        self.assertEqual(r['voice'],'completed',r)
                    self.turn('next')
            self.assertEqual(len(set(seen)),self.lesson['mandatory_total'])
            final=self.receipt()
            print('SUMMARY',unit,final,flush=True)
            self.assertEqual(final['status'],'completed')
            self.assertEqual(final['voice'],'completed')
            self.client.get(self.url)
            self.assertEqual(self.receipt()["seq"],final["seq"])
        self.assertNotIn('011',self.dev.calls)
        self.assertIn('011_1_1',self.dev.calls)
        self.assertIn('speakingAct2',self.dev.calls)
        self.assertIn('037',self.dev.calls)
        self.assertIn('038',self.dev.calls)
        self.assertTrue(set(('hello','invite','praise','left_invite'))<=set(self.dev.calls))
    def test_pause_and_logout(self):
        self.start(LISTEN,quiet=True)
        self.assertEqual(self.receipt()['status'],'idle')
        self.turn('quiet_off');self.turn('pause');self.turn('resume')
        self.assertEqual(self.dev.calls,[])
        self.client.post(URL+'/output/disconnect',json={})
        self.correct()
        self.assertEqual(self.dev.calls,[])
    def test_receipts_are_reads(self):
        self.start(LISTEN)
        r=self.receipt()
        self.assertEqual(r['status'],'completed')
        calls=self.dev.calls.copy()
        self.receipt();self.client.get(self.url)
        self.assertEqual(self.dev.calls,calls)
        self.assertEqual(self.client.post(URL+'/output/lessons/'+self.lesson['id']+'/send',json={'previous':0,'version':self.lesson['version'],'voice':'xiaoyu'}).status_code,409)
    def test_missing_receipt(self):
        self.dev.bad='lost'
        perform=lambda:player.Performance(self.path.parent/'blank',Cue('grin',('nod',)),lambda:True,self.dev).play()
        self.assertEqual(perform()['reason'],'unconfirmed_motion')
        self.assertEqual(perform()['reason'],'protection')
        self.assertEqual(self.dev.calls.count('011_1_1'),1)
    def test_protection(self):
        for key in ['charge','lock','busy']:
            self.dev.bad=key
            r=player.Performance(self.path.parent/'blank',Cue('smile',('arm_invite',)),lambda:True,self.dev).play()
            self.assertTrue(r['reason'])
        self.assertNotIn('invite',self.dev.calls)
    def test_missing_single_nod_never_uses_out_of_range_011(self):
        def wireless(path,body=None):
            result=self.dev(path,body)
            if path=='/capabilities':
                result['actions']=[d for d in result['actions'] if d['id']!='011_1_1']
            return result
        r=player.Performance(self.path.parent/'blank',Cue('grin',('nod',)),lambda:True,wireless).play()
        self.assertEqual(r['reason'],'unsupported_action')
        self.assertEqual(r['unsupported'],['nod'])
        self.assertEqual(r['face'],'completed')
        self.assertEqual(r['motions'],[])
        self.assertEqual(self.dev.calls,['emo_016'])
    def test_background(self):
        foreground.clear()
        self.start(SPEAK)
        self.assertEqual(self.receipt()['status'],'idle')
        self.assertEqual(self.dev.calls,[])

    def test_calibration_never_cuts_the_original(self):
        data=player.recording(self.folder,Cue("smile",recording="finish"))
        with player.wave.open(io.BytesIO(data)) as before:
            original=before.readframes(before.getnframes())
        self.assertEqual(player.alignment(data,None),(1000,0))
        for key in ("arm_hello","arm_praise","arm_invite","left_invite","soft_nod","tilt","shake"):
            lead,wait=player.alignment(data,key)
            self.assertEqual(lead,1883 if key.startswith("arm") or key=="left_invite" else 1333)
            self.assertLess(wait,lead+177)
            with player.wave.open(io.BytesIO(player.padded(data,lead))) as new:
                self.assertEqual(new.readframes(new.getnframes()),bytes(32*lead)+original)

    def test_no_late_expression_after_audio_failure(self):
        obj=player.Performance(self.folder,Cue("smile"),lambda:True,self.dev)
        obj.sent=time.monotonic()
        obj.wav=b"test"
        obj.face_offset=1880
        obj.jobs["voice"]=SimpleNamespace(done=lambda:True)
        self.assertEqual(obj.transmit("face","/command",{}),"not_sent")
        self.assertFalse(self.dev.calls)
    def test_capabilities_use_only_paired_transport(self):
        data=self.client.get(URL+'/output/capabilities').json()
        self.assertTrue(data['poseOK'] and data['powerOK'])
        self.assertIn('011_1_1',data['actions'])
        self.assertEqual(self.dev.calls,[])
        self.client.post(URL+'/output/disconnect',json={})
        self.assertEqual(self.client.get(URL+'/output/capabilities').status_code,409)

    def test_original_speaking_cues(self):
        from app import speaking_workshop as original
        for scenario in ('A','B'):
            for index,card in enumerate(original.cards(scenario)):
                rows=[{'required_id':x.key,'outcome':'independent'} for x in original.cards(scenario)[:index]]
                snap=dict(robot={'expression':'smile'},track='speaking',rounds=rows,required_id=card.key,
                          exercise=dict(question=card.goal,passage=card.line,facts=dict(kind='exchange',scenario=scenario,card=card.key)))
                cue=plan(snap,'next',{})
                self.assertEqual(cue.line,card.line)
                self.assertEqual(cue.gestures,('nod',) if card.key in {'time','details','verify'} else
                                 (() if card.gesture=='rest' else (card.gesture,)))
                self.assertEqual(cue.face,{'time':'grin','distance':'cool','impact':'clever','verify':'energized'}.get(card.key,card.face))
                self.assertIsNone(plan(snap,'resume',{}))
                self.assertIsNone(plan(snap,'invite',{}))
                self.assertIsNone(plan({**snap,'quiet':True},'next',{}))

if __name__=='__main__':unittest.main(verbosity=2)
