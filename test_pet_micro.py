import math,unittest,tempfile,tkinter as tk,importlib,hashlib
from pathlib import Path
from types import SimpleNamespace
from pet_micro import Micro
from fish_gestures import Pointer
class Link:
    def __init__(self):self.sent=[];self.pointers=[]
    def pointer(self,**r):self.pointers.append(r)
class MicroTests(unittest.TestCase):
    def setUp(self):
        self.now=0.;self.link=Link();self.m=Micro(lambda:self.now,self.link,{'micro':True});self.rect=(0,0,200,200)
    def event(self,a,p=(100,40),allowed=True):return self.m.record(a,p,self.rect,allowed=allowed)
    def test_unique_ids_same_clock(self):
        self.event('down');a=self.link.pointers[-1]['drag_id'];self.event('up');self.event('down');self.assertNotEqual(a,self.link.pointers[-1]['drag_id'])
    def test_locked_geometry(self):
        self.event('down');self.rect=(500,500,200,200);self.event('move');self.assertEqual(self.link.pointers[0]['center'],[100,100]);self.assertNotIn('center',self.link.pointers[1])
    def test_up_expires(self):
        self.event('down');self.event('up');self.event('up');self.assertEqual(len(self.link.pointers),2)
    def test_cancel_once(self):
        self.event('down');self.m.cancel();self.m.cancel();self.event('up');self.assertEqual([r['action'] for r in self.link.pointers],['down','cancel'])
    def test_replace_down_cancels(self):
        self.event('down');self.event('down');self.assertEqual([r['action'] for r in self.link.pointers],['down','cancel','down'])
    def test_offline_no_forward(self):self.event('down',allowed=False);self.event('up');self.assertEqual(self.link.pointers,[])
    def test_hover_dwell(self):
        self.m.hover((10,10),True);self.now=.59;self.m.hover((10,10),True);self.assertIsNone(self.m.frame()['clip']);self.now=.6;self.m.hover((10,10),True);self.assertEqual(self.m.frame()['clip'],'peek')
    def test_hover_busy_negative(self):
        self.m.hover((0,0),True);self.now=1;self.m.hover((0,0),True,True);self.assertEqual(self.m.frame()['line'],'')
    def test_hover_move_resets(self):
        self.m.hover((0,0),True);self.now=.5;self.m.hover((10,0),True);self.now=.8;self.m.hover((10,0),True);self.assertEqual(self.m.frame()['line'],'')
    def test_leave_clears(self):
        self.m.hover((0,0),True);self.now=1;self.m.hover((0,0),True);self.m.hover((0,0),False);self.assertEqual(self.m.frame()['line'],'')
    def test_hover_once_per_visit(self):
        self.m.hover((0,0),True);self.now=1;self.m.hover((0,0),True);said=dict(self.m.said);self.now=10;self.m.hover((0,0),True);self.assertEqual(said,self.m.said)
    def test_no_repeat_line_in_60s(self):
        lines=[]
        for _ in range(4):
            self.m.hover((0,0),False);self.m.hover((0,0),True);self.now+=1;self.m.hover((0,0),True);lines.append(self.m.frame()['line'])
        self.assertEqual(len(set(lines[:3])),3);self.assertEqual(lines[3],'')
    def test_tap_is_visual_only(self):
        self.event('down');d=self.m.track;self.event('up');self.m.release(d,(100,40));self.assertEqual(self.m.frame()['clip'],'cheer');self.assertEqual(self.link.sent,[])
    def test_drag_not_tap(self):
        self.event('down');self.now=.1;self.event('move',(120,40));d=self.m.track;self.event('up',(120,40));self.m.release(d,(120,40));self.assertNotEqual(self.m.frame()['clip'],'cheer')
    def test_busy_tap_negative(self):
        self.event('down');d=self.m.track;self.event('up');self.m.release(d,(100,40),True);self.assertIsNone(self.m.frame()['clip'])
    def test_double_visual_only(self):self.m.double();self.assertEqual(self.m.frame()['clip'],'dizzy');self.assertEqual(self.link.pointers,[])
    def test_double_busy_negative(self):self.m.double(True);self.assertIsNone(self.m.frame()['clip'])
    def test_drag_direction(self):self.m.dragging(-10);self.assertEqual(self.m.frame()['clip'],'walk_left');self.m.dragging(10);self.assertEqual(self.m.frame()['clip'],'walk_right')
    def test_drag_busy_negative(self):self.m.dragging(10,True);self.assertIsNone(self.m.frame()['clip'])
    def test_inertia_bounded_and_returns(self):
        self.event('down');self.now=.01;self.event('move',(300,40));d=self.m.track;self.event('up',(300,40));self.m.release(d,(300,40));self.now=.19;self.assertLessEqual(math.hypot(*self.m.frame()['offset']),24);self.assertGreater(self.m.frame()['offset'][0],0);self.now=.5;self.assertEqual(self.m.frame()['offset'],(0.,0.))
    def test_edge_two_frames(self):self.m.edge();self.assertEqual(self.m.frame()['sy'],.96);self.now=.09;self.assertEqual(self.m.frame()['sy'],1.)
    def test_speed_bounds(self):
        for a,expected in [(-1,.8),(0,.8),(1,1.3),(4,1.3)]:self.m.event({'event':'persona_mood','payload':{'arousal':a}});self.assertEqual(self.m.frame()['speed'],expected)
    def test_retreat(self):self.m.event({'event':'persona_gesture','payload':{'gesture':'step_back','seconds':1}});self.assertEqual(self.m.frame()['clip'],'wait');self.assertEqual(self.link.sent,[])
    def test_feature_switch(self):
        self.m.configure({'micro':True,'micro_tap':False});self.m.double();self.assertIsNone(self.m.frame()['clip'])
    def test_pointer_off_local_tap_works(self):
        self.m.configure({'micro':True,'micro_pointer':False});self.event('down');d=self.m.track;self.event('up');self.m.release(d,(100,40));self.assertEqual(self.link.pointers,[]);self.assertEqual(self.m.frame()['clip'],'cheer')
    def test_disabled_is_identity(self):
        self.m.configure({'micro':False});self.event('down');self.m.hover((0,0),True);self.now=1;self.m.hover((0,0),True);self.m.double();self.m.dragging(10);self.m.edge();self.m.event({'event':'persona_mood','payload':{'arousal':1}})
        self.assertEqual(self.m.frame(),dict(clip=None,line='',speed=1.,offset=(0.,0.),sy=1.));self.assertEqual(self.link.pointers,[]);self.assertEqual(self.link.sent,[])
    def feed(self,points,dt):
        detector=Pointer({});out=[]
        for i,p in enumerate(points):
            self.now=i*dt;self.event('down' if i==0 else 'move',p)
            r=detector.feed(self.link.pointers[-1],self.now)
            if r:out.append(r[0])
        self.event('up',points[-1]);r=detector.feed(self.link.pointers[-1],self.now)
        if r:out.append(r[0])
        return out
    def test_backend_stroke_exactly_once(self):self.assertEqual(self.feed([(86,40),(114,40),(86,40),(114,40),(86,40),(114,40)],.16),['pet_stroked'])
    def test_backend_spin_exactly_once(self):self.assertEqual(self.feed([(100+64*math.cos(math.radians(a)),100+64*math.sin(math.radians(a))) for a in range(0,560,40)],.07),['pet_spun'])
    def test_stationary_tap_not_backend_stroke(self):self.assertEqual(self.feed([(100,40),(100,40)],.1),[])

class Integration(unittest.TestCase):
    def test_no_micro_preserves_legacy_commands_and_clip_trace(self):
        import pet_settings
        M=importlib.import_module('摄像头桌宠')
        def trace(disabled_callbacks):
            with tempfile.TemporaryDirectory() as folder:
                root=tk.Tk();root.withdraw();link=M.FakeLink();now=[100.]
                path=Path(folder)/'settings.json'
                pet_settings.save(dict(pet_settings.DEFAULTS,micro=False,free=False,roam=False),path)
                pet=M.Pet(root,link,clock=lambda:now[0],rng=__import__('random').Random(7),log_dir=folder,settings_path=str(path),headless=True)
                out=[]
                try:
                    for n,p in [('ready',{}),('state',{'sensing':True,'phase':'idle'}),('activity_changed',{'activity':'疑似读书'}),('ask_rest',{'deadline':110}),('rest_started',{'deadline':130}),('rest_finished',{})]:
                        now[0]+=.1
                        if disabled_callbacks:
                            pet.micro.hover((10,10),True);pet.micro.double();pet.micro.edge()
                            pet.micro.event({'event':'persona_mood','payload':{'arousal':1}})
                        pet.handle({'event':n,'payload':p,'t':now[0]})
                        pet.redraw(force=True);out.append((tuple(link.sent),pet.clip))
                    return out
                finally:pet.close()
        self.assertEqual(trace(False),trace(True))

    def test_window_capture_loss_and_cancel_once(self):
        import pet_settings
        M=importlib.import_module('摄像头桌宠')
        with tempfile.TemporaryDirectory() as folder:
            root=tk.Tk();root.withdraw();link=M.FakeLink();now=[100.]
            path=Path(folder)/'settings.json';pet_settings.save(dict(pet_settings.DEFAULTS,micro=True,free=True),path)
            pet=M.Pet(root,link,clock=lambda:now[0],settings_path=str(path),log_dir=folder,headless=True)
            try:
                pet.brain.online=pet.brain.sensor=True;c=pet.character
                e=SimpleNamespace(x=40,y=20,x_root=int(c.x)+40,y_root=int(c.y)+20,state=1)
                c.down(e);c.cancel();c.cancel();c.up(e)
                self.assertEqual([r['action'] for r in link.pointers],['down','cancel'])
            finally:pet.close()

    def test_disabling_mid_capture_releases_window_grab(self):
        import pet_settings
        M=importlib.import_module('摄像头桌宠')
        with tempfile.TemporaryDirectory() as folder:
            root=tk.Tk();root.withdraw();link=M.FakeLink();now=[100.]
            path=Path(folder)/'settings.json';pet_settings.save(dict(pet_settings.DEFAULTS,micro=True,free=True),path)
            pet=M.Pet(root,link,clock=lambda:now[0],settings_path=str(path),log_dir=folder,headless=True)
            try:
                pet.brain.online=pet.brain.sensor=True;c=pet.character
                e=SimpleNamespace(x=40,y=20,x_root=int(c.x)+40,y_root=int(c.y)+20,state=1)
                c.down(e);pet._setting('set_micro');c.up(e)
                self.assertEqual([r['action'] for r in link.pointers],['down','cancel'])
                self.assertIsNone(c.root.grab_current());self.assertFalse(pet.micro.enabled)
            finally:pet.close()
