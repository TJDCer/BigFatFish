"""Contract tests using a synthetic clock, no camera, no real waits."""
from pathlib import Path
from contextlib import redirect_stdout
from io import StringIO
import unittest,json
from fish_core import Engine
from fish_config import DEFAULTS

ROOT=Path(__file__).resolve().parent
class Domain(unittest.TestCase):
    def setUp(self):
        self.now=0; self.e=Engine(dict(DEFAULTS),lambda:self.now); self.log=[]
    def feed(self,t,typ,**kw):
        self.now=t
        with redirect_stdout(StringIO()) as out:
            events=self.e.handle(dict(type=typ,**kw))
        self.assertEqual(out.getvalue(),''); self.log.extend(events); return events
    def cmd(self,t,name,**kw): return self.feed(t,'cmd',name=name,**kw)
    def obs(self,t,up=True,closed=False,faces=1): return self.feed(t,'obs',faces=faces,up=up,closed=closed,yaw=0)
    def nod(self,t):
        for dt,up in ((.01,True),(.16,True),(.21,False),(.36,False),(.41,True),(.56,True)): self.obs(t+dt,up)
    def domain(self):return [e for e in self.log if e['event']!='activity_changed']
    def names(self):return [e['event'] for e in self.domain()]
    def fixture(self,name):
        for line in (ROOT/'replays'/f'{name}.jsonl').read_text(encoding='utf8').splitlines():
            r=json.loads(line); self.feed(r.pop('t'),r.pop('type'),**r)
    def test_nod_replay(self):
        self.fixture('nod')
        pairs=[(e['event'],e['interaction_id']) for e in self.log if 'interaction_id'in e]
        self.assertEqual(pairs,[('ask_rest','i1'),('rest_started','i1'),('rest_finished','i1'),('ask_rest','i2'),('ask_expired','i2'),('ask_rest','i3'),('ask_expired','i3'),('ask_rest','i4'),('ask_expired','i4'),('ask_rest','i5'),('ask_expired','i5'),('ask_rest','i6'),('ask_expired','i6')]); self.assertEqual([e['payload']['source'] for e in self.log if e['event']=='ask_rest'],['manual']*4+['auto','manual']); self.assertIsNone(self.e.kind)
    def test_pre_invite_motion_no_confirmation(self):
        self.nod(0); self.cmd(1,'ask'); self.obs(1.1); self.obs(1.3); self.feed(6,'tick'); self.assertEqual(self.names(),['ask_rest','ask_expired']);self.assertIsNone(self.e.kind)
    def test_gap_restarts_sequence(self):
        self.cmd(0,'ask'); self.obs(.01); self.obs(.15); self.obs(.2,False); self.obs(.36,False); self.obs(1); self.obs(1.16); self.feed(5,'tick'); self.assertEqual(self.names(),['ask_rest','ask_expired']); self.assertEqual(self.domain()[1]['payload']['reason'],'timeout')
    def test_long_closure_no_meditation_and_one_shot(self):
        self.cmd(0,'meditation',value=True)
        self.assertEqual(self.domain()[-1]['payload']['code'],'invalid_record')
        for n in range(300): self.obs(.1+.25*n,closed=True)
        self.assertEqual(self.names(),['error','ask_rest','ask_expired'])
        self.assertIn('持续闭眼',[e['payload'].get('activity') for e in self.log]); self.assertIsNone(self.e.kind)
        self.assertNotIn('meditation',self.e.snapshot(80))
    def test_recent_level_single_dip_and_return_at_low_fps(self):
        self.obs(0); self.obs(.25); self.cmd(.35,'ask'); self.obs(.55,False); self.obs(.8); self.obs(1.05)
        self.assertEqual(self.names(),['ask_rest','rest_started']); self.assertEqual(self.domain()[-1]['payload']['source'],'nod')

    def test_stale_or_down_level_before_ask_cannot_prime(self):
        self.obs(0); self.obs(.1); self.cmd(.48,'ask'); self.obs(.55,False); self.obs(.65,False); self.obs(.75); self.obs(.85)
        self.feed(5.48,'tick'); self.assertEqual(self.names(),['ask_rest','ask_expired'])
        self.obs(6); self.obs(6.1); self.obs(6.2,False); self.cmd(6.22,'ask'); self.obs(6.3,False); self.obs(6.4,False); self.obs(6.5); self.obs(6.6)
        self.feed(11.22,'tick'); self.assertEqual(self.names(),['ask_rest','ask_expired']*2)

    def test_blink_preserves_steps_but_never_supplies_pose(self):
        self.cmd(0,'ask'); self.obs(.01); self.obs(.12); self.obs(.19,False); self.obs(.29,False)
        self.obs(.31,False,True); self.obs(.38,True,True); self.obs(.49); self.obs(.59)
        self.assertEqual(self.names(),['ask_rest','rest_started'])
        self.feed(21,'tick'); self.cmd(22,'ask'); self.obs(22.01); self.obs(22.12)
        self.obs(22.19,False,True); self.obs(22.28,False,True); self.obs(22.36); self.obs(22.5); self.feed(27,'tick')
        self.assertEqual(self.names()[-2:],['ask_rest','ask_expired'])

    def test_prolonged_closed_or_missing_faces_cannot_bridge_dip_and_return(self):
        for kind in ('closed','absent','multiple','unknown'):
            with self.subTest(kind=kind):
                self.setUp(); self.cmd(0,'ask'); self.obs(.02); self.obs(.14); self.obs(.2,False); self.obs(.32,False)
                if kind=='closed': self.obs(.35,False,True); self.obs(.60,True,True); self.obs(.72)
                elif kind=='absent': self.obs(.35,False,True,faces=0)
                elif kind=='multiple': self.obs(.35,False,False,faces=2)
                else: self.obs(.35,None,None)
                self.obs(.8); self.obs(.95); self.feed(5,'tick')
                self.assertEqual(self.names(),['ask_rest','ask_expired'])

    def test_separate_nod_pose_for_small_dip_does_not_require_activity_down(self):
        self.cmd(0,'ask')
        for t,nod_up in [(0.01,True),(.1,True),(.2,False),(.3,False),(.4,True),(.5,True)]:
            self.feed(t,'obs',faces=1,up=True,nod_up=nod_up,closed=False,yaw=0)
        self.assertEqual(self.names(),['ask_rest','rest_started'])
        self.assertFalse(any(e['payload'].get('activity')=='疑似读书' for e in self.log))

    def test_button_requires_matching_live_invitation(self):
        self.cmd(0,'confirm_rest'); self.cmd(.1,'ask'); self.cmd(.2,'confirm_rest'); self.cmd(.3,'confirm_rest',value='i0'); self.cmd(5.1,'confirm_rest',value='i1'); self.cmd(6,'ask'); self.cmd(6.1,'confirm_rest',value='i1'); self.cmd(6.2,'confirm_rest',value='i2'); self.cmd(6.3,'confirm_rest',value='i2')
        self.assertEqual(self.names(),['error','ask_rest','error','error','ask_expired','error','ask_rest','error','rest_started','error']);self.assertEqual(self.domain()[-2]['interaction_id'],'i2'); self.assertEqual(self.domain()[-2]['payload']['source'],'button')
        self.assertTrue(all(e['payload']['code']=='unavailable' for e in self.log if e['event']=='error'))

    def test_pomodoro_fixture(self):
        self.fixture('pomodoro')
        self.assertEqual(self.names(),['focus_started','timer_paused','timer_resumed','timer_skipped','focus_started','sensing_changed','focus_completed','break_started','break_finished']+['focus_started','focus_completed','break_started','break_finished']*3+['state']); self.assertEqual(self.e.completed,4); self.assertEqual(self.e.phase,'idle')
        breaks=[e for e in self.log if e['event']=='break_started']; self.assertEqual([e['payload']['phase'] for e in breaks],['short_break']*3+['long_break']);self.assertEqual([e['session_id'] for e in breaks],['s2','s3','s4','s5']);self.assertEqual(breaks[-1]['payload']['deadline'],7825)
    def test_conflicts_fixture(self):
        self.fixture('conflicts')
        self.assertEqual(self.names(),['focus_started','ask_rest','timer_paused','rest_started','rest_finished','timer_resumed','ask_rest','timer_paused','rest_started','rest_finished','timer_stopped','focus_started','ask_rest','ask_expired','focus_completed','break_started','error','break_finished','state']); self.assertEqual(self.domain()[5]['payload']['deadline'],1520); self.assertEqual(self.domain()[9]['payload']['reason'],'stop');self.assertEqual(self.domain()[13]['payload']['reason'],'phase_changed'); self.assertEqual(self.e.phase,'idle');self.assertEqual(self.e.completed,1)
    def test_manual_pause_cancels_micro_resume(self):
        self.cmd(0,'start'); self.cmd(1,'ask');self.nod(1);self.cmd(2,'pause');self.feed(22,'tick');self.assertEqual(self.names(),['focus_started','ask_rest','timer_paused','rest_started','rest_finished']);self.assertTrue(self.e.paused);self.assertEqual(self.e.session,'s1');self.assertEqual(self.e._remaining(22),1498.44)
    def test_manual_resume_ends_micro_and_never_double_resumes(self):
        self.cmd(0,'start'); self.cmd(1,'ask'); self.nod(1); self.cmd(2,'resume'); self.feed(22,'tick')
        self.assertEqual(self.names(),['focus_started','ask_rest','timer_paused','rest_started','rest_finished','timer_resumed'])
        self.assertEqual(self.domain()[-2]['payload']['reason'],'user_resumed'); self.assertFalse(self.e.paused)
    def test_long_jump_deadlines_and_stop_at_deadline(self):
        self.cmd(0,'start'); self.cmd(1500,'stop');self.cmd(1500.1,'start');self.feed(9999,'tick'); self.assertEqual(self.names(),['focus_started','timer_stopped','focus_started','focus_completed','break_started','break_finished']);self.assertEqual([e['t'] for e in self.domain()[-3:]],[3000.1,3000.1,3300.1]);self.assertEqual(self.e.phase,'idle'); self.assertEqual(self.e.completed,1)
    def test_quit_priority_and_no_ghosts(self):
        self.cmd(0,'ask');self.cmd(5,'quit');self.feed(60,'tick');self.assertEqual(self.names(),['ask_rest','ask_expired','bye']);self.assertEqual(self.domain()[1]['payload']['reason'],'quit');self.assertTrue(self.e.done);self.assertFalse(self.e.sensing)
    def test_no_parallel_invites(self):
        self.cmd(0,'invite_cup');self.cmd(1,'ask'); self.cmd(1.1,'invite_cup');self.cmd(2,'pause_sensing'); self.assertEqual(self.names(),['cup_preparing','error','error','cup_expired','sensing_changed']);self.assertFalse(self.e.cup_active);self.assertEqual(self.domain()[0]['interaction_id'],self.domain()[3]['interaction_id']);self.assertFalse(self.e.sensing)
    def test_focus_quiet_gestures(self):
        self.cmd(0,'start'); self.fixture('gestures'); interactions=[e for e in self.log if e['event'] in ('pet_stroked','pet_spun')]; self.assertEqual([e['event'] for e in interactions],['pet_stroked','pet_spun']); self.assertTrue(all(e['payload']['quiet'] and e['session_id']=='s1' for e in interactions)); self.assertNotEqual(interactions[0]['interaction_id'],interactions[1]['interaction_id']); self.assertEqual(self.e.phase,'focusing')
    def test_calibration_and_malformed_obs(self):
        self.cmd(0,'ask');self.cmd(.1,'calibrate',value='straight');self.feed(.2,'obs',faces=True); self.assertEqual(self.names(),['ask_rest','ask_expired','calibration_requested','error']);self.assertIsNone(self.e.kind)

if __name__=='__main__': unittest.main()
