"""No camera, weights, GUI, Internet or CV libraries needed by these tests."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from fish_camera import Camera, _Calibration, _Cups, _Inbox, _debug_key


class CalibrationTests(unittest.TestCase):
    def test_valid_samples_medians_and_hysteresis(self):
        c = _Calibration()
        with self.assertRaises(ValueError):
            c.begin('down')
        c.begin('straight')
        for t in (0,.21,.42,.63):
            self.assertEqual(c.update(t,(.4,.3,.4),.6),(None,None))
        self.assertEqual(c.neutral,.4)
        c.begin('down')
        for t in (.7,.91,1.12,1.33):
            v=c.update(t,(.5,.3,.4),.6)
        self.assertEqual(v,(False,False))
        self.assertEqual(c.update(1.4,(.43,.1,.1),.6),(False,True))
        self.assertEqual(c.update(1.5,(.42,.1,.4),.6),(True,False))
        self.assertEqual(c.update(1.6,None,.6),(None,None))

    def test_shallow_nod_separate_from_reading_pose(self):
        c=_Calibration(); c.neutral,c.down,c.eyes=0.4,0.6,(0.3,0.3)
        for t,p,activity_up,nod_up in [(0.,.4,True,True),(.1,.45,True,False),(.2,.42,True,True)]:
            self.assertEqual(c.update(t,(p,.3,.3),.6),(activity_up,False))
            self.assertIs(c.nod_up,nod_up)
        self.assertEqual(c.update(.3,None,.6),(None,None)); self.assertIsNone(c.nod_up)

    def test_missing_or_stalled_calibration_requires_new_samples(self):
        c=_Calibration(); c.begin('straight')
        for t in (0,.25,.49): c.update(t,(.4,.3,.4),.6)
        c.update(.55,None,.6)
        for t in (.65,.85,1.35,2.05): c.update(t,(.4,.3,.4),.6)
        self.assertIsNone(c.neutral)
        self.assertEqual(len(c.samples),1)


class AdapterTests(unittest.TestCase):
    def test_missing_cup_weights_is_lazy_and_nonfatal(self):
        errors=[]
        with tempfile.TemporaryDirectory() as tmp:
            cups=_Cups(Path(tmp)/'missing.pt',errors.append)
            self.assertEqual(errors,[])
            self.assertIsNone(cups.detect(None))
            self.assertIsNone(cups.detect(None))
            self.assertEqual(len(errors),1)
            self.assertIn('容器',errors[0])

    def test_yolo_result_is_container_candidate_list(self):
        cups=_Cups(None,self.fail)
        cups.model=Mock(); cups.model.names={39:'bottle',41:'cup',47:'wine glass'}; cups.cup_ids=[39,41,47]
        boxes=MockBoxes([[.4,.2,.1,.2],[.6,.2,.1,.2]])
        # 给每个框一个类别与置信度，覆盖多容器检测。
        boxes.cls=[41,39]; boxes.conf=[.8,.5]
        cups.model.predict.return_value=[Mock(boxes=boxes)]
        self.assertEqual(cups.detect('frame'),
                         [{'class':'cup','box':[.4,.2,.1,.2],'confidence':.8},
                          {'class':'bottle','box':[.6,.2,.1,.2],'confidence':.5}])
        self.assertEqual(cups.model.predict.call_args.kwargs['classes'],[39,41,47])
        self.assertTrue(cups.ready)

    def test_poll_drops_stale_and_bounds_frame_queue(self):
        inbox=_Inbox(); t=time.monotonic()
        inbox.put({'type':'error','message':'keep'})
        for i in range(80):
            inbox.put(dict(type='obs',captured_at=t,frame=i))
        inbox.put(dict(type='obs',captured_at=t-10,frame=-1))
        items=inbox.take(); self.assertLessEqual(len(items),33)
        self.assertEqual(items[0]['message'],'keep')
        self.assertEqual(items[-1]['frame'],79)
        self.assertEqual(inbox.take(),[])

    def test_debug_controls_match_engine_commands(self):
        self.assertEqual(_debug_key(ord('C')),{'name':'calibrate','value':'straight'})
        self.assertEqual(_debug_key(ord('d')),{'name':'calibrate','value':'down'})
        self.assertEqual(_debug_key(ord('r')),{'name':'ask'})
        self.assertEqual(_debug_key(27),{'name':'quit'})
        self.assertIsNone(_debug_key(255))

    def test_protocol_subprocess_isolated_from_prints_and_native_fd_and_restart(self):
        # A real child process, synthetic _worker. Fake a permanently stuck
        # native read: parent must keep polling, release promptly, then restart.
        real_popen=subprocess.Popen
        fixture="""import os,sys,time,fish_camera as fc
from unittest.mock import patch
def worker(debug,emit):
 print('python diagnostic', flush=True);os.write(1,b'native diagnostic\\n')
 emit({'type':'obs','captured_at':time.monotonic(),'faces':1,'up':True,'closed':False,'yaw':0.,'cup':None})
 time.sleep(10)
with patch.object(fc,'_worker',worker): raise SystemExit(fc._child_main())
"""
        camera=Camera(debug=True)
        with tempfile.TemporaryFile() as logs:
            def launch(args,**kwargs):
                kwargs['stderr']=logs
                return real_popen([sys.executable,'-X','utf8','-u','-c',fixture],**kwargs)
            try:
                with patch('fish_camera.subprocess.Popen',side_effect=launch):
                    for _ in range(2):
                        camera.start(); child=camera.proc
                        deadline=time.monotonic()+5; out=[]
                        while not out and time.monotonic()<deadline:
                            out=camera.poll(); time.sleep(.005)
                        self.assertEqual([m['type'] for m in out],['obs'])
                        start=time.monotonic(); camera.pause()
                        self.assertLess(time.monotonic()-start,1.5)
                        self.assertIsNotNone(child.poll())
                        self.assertEqual(camera.poll(),[])
                logs.seek(0); data=logs.read().decode()
                self.assertEqual(data.count('native diagnostic'),2)
                self.assertEqual(data.count('python diagnostic'),2)
            finally:
                camera.close()

    def test_worker_reads_once_draws_eye_points_and_releases_on_disconnect(self):
        import types
        import fish_camera as fc
        from unittest.mock import MagicMock
        cv=MagicMock(); cap=cv.VideoCapture.return_value
        frame=Mock(shape=(480,640,3)); cap.read.side_effect=[(True,frame),(False,None)]
        cv.waitKey.return_value=ord('r'); cv.getWindowProperty.return_value=1
        he=MagicMock(); he.cv2=cv; he.CAMERA=0; he.EYE_CLOSED_RATIO=.6
        he.LEFT_EYE=(33,); he.RIGHT_EYE=(263,); he.MIN_FACE_WIDTH=90
        he.distance.return_value=120; he.face_metrics.return_value=(.4,.3,.3,[])
        face=[types.SimpleNamespace(x=.5,y=.5)]*478
        detector=he.vision.FaceLandmarker.create_from_options.return_value.__enter__.return_value
        detector.detect_for_video.return_value.face_landmarks=[face]
        events=[]
        with patch.dict(sys.modules,{'he':he}),patch.object(fc,'Thread'),patch.object(fc._Cups,'detect',side_effect=AssertionError('YOLO used without invitation')):
            with self.assertRaisesRegex(RuntimeError,'中断'):
                fc._worker(True,events.append)
        self.assertEqual([m['type'] for m in events],['obs','cmd'])
        self.assertEqual(events[0]['camera_stage'],'streaming')
        self.assertIsNone(events[0]['closed'])  # not calibrated, not a negative reading
        self.assertEqual(events[1]['name'],'ask')
        self.assertEqual(cv.circle.call_count,2)
        self.assertEqual(cv.circle.call_args.args[3],(0,255,255))
        cap.release.assert_called_once(); cv.destroyAllWindows.assert_called_once()

    def test_no_optional_dependencies_on_import(self):
        p=subprocess.run([sys.executable,'-S','-c',"import fish_camera,sys; assert not {'cv2','mediapipe','ultralytics','he'} & set(sys.modules)"],capture_output=True)
        self.assertEqual(p.returncode,0,p.stderr)


class _Row(list):
    def tolist(self): return list(self)

class _DetBox:
    def __init__(self,x,y,w,h,cls,conf):
        self.xywhn=[_Row([x,y,w,h])]; self.cls=[cls]; self.conf=[conf]

class MockBoxes:
    def __init__(self,rows):
        self.rows=rows; self.cls=[41]*len(rows); self.conf=[.5]*len(rows)
    def __len__(self): return len(self.rows)
    def __iter__(self):
        return iter(_DetBox(r[0],r[1],r[2],r[3],c,cf) for r,c,cf in zip(self.rows,self.cls,self.conf))


if __name__=='__main__': unittest.main()
