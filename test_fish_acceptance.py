"""子进程黑箱验收。仅 Python 标准库，没有对状态机、摄像头或模型的内部导入。"""
import json
import math
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parent
ENTRY = ROOT / '大肥鱼.py'


def cmd(t, name, **extra):
    return dict(t=t, type='cmd', name=name, **extra)


def tick(t):
    return dict(t=t, type='tick')


def obs(t, up=True, closed=False, faces=1, **extra):
    return dict(t=round(t, 4), type='obs', faces=faces, up=up, closed=closed,
                yaw=0. if faces == 1 else None, **extra)


def nod(t):
    return [obs(t+i/10, up) for i, up in enumerate([True]*3+[False]*3+[True]*3)]


def pointer(t, action, ident, x, y, lx=.5, ly=.4, hit='head'):
    event = dict(t=round(t,4), type='pointer', action=action, drag_id=ident,
                 local=[lx,ly], screen=[x,y], hit=hit)
    if action=='down': event.update(center=[200,200], size=[200,200])
    return event


class Acceptance(unittest.TestCase):
    def trace(self, records):
        wire=''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in records)
        # -S : 禁止依靠 site-packages 中的模型库、摄像头 GUI 或测试框架。
        result=subprocess.run([sys.executable,'-S','-B','-X','utf8',str(ENTRY),
                               '--mode','replay','--replay','-'], input=wire,
                              text=True,encoding='utf-8',capture_output=True,
                              cwd=ROOT,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr+'\n'+result.stdout)
        events=[json.loads(line) for line in result.stdout.splitlines()]
        self.assertTrue(events, 'stdout 没有事件')
        self.assertEqual(events[0]['event'],'ready')
        self.assertEqual(events[0]['payload']['mode'],'replay')
        for e in events:
            self.assertEqual(e['v'],1)
            self.assertIsInstance(e['payload'],dict)
            self.assertTrue(math.isfinite(e['t']))
        self.assertEqual([e['t'] for e in events],sorted(e['t'] for e in events))
        return events

    def seq(self, events, expected, ignore=()):
        actual=[e for e in events if e['event'] not in ('ready','activity_changed',*ignore)]
        self.assertEqual([e['event'] for e in actual],expected,events)
        return actual

    def same_id(self, events, field='interaction_id'):
        vals=[e[field] for e in events]
        self.assertTrue(all(isinstance(x,str) and x for x in vals))
        self.assertEqual(len(set(vals)),1)
        return vals[0]

    def test_nod_starts_then_rest_finishes_and_state_is_idle(self):
        events=self.trace([cmd(0,'ask'),*nod(.1),tick(21),cmd(21.1,'get_state')]);
        asks,start,end,state=self.seq(events,['ask_rest','rest_started','rest_finished','state'])
        self.same_id([asks,start,end]); self.assertAlmostEqual(end['t']-start['t'],20,places=4)
        self.assertIsNone(state['payload']['interaction']); self.assertEqual(state['payload']['phase'],'idle')

    def test_negative_gestures_never_confirm(self):
        traces={
            'silence':[],
            'held down':[obs(.1*i,False) for i in range(1,24)],
            'closed only':[obs(.1*i,True,True) for i in range(1,24)],
            'lost midway':[obs(.1),obs(.3),obs(.5,False),obs(.7,False),obs(.8,None,None,0),obs(.9),obs(1.2)],
            'gap midway':[obs(.1),obs(.3),obs(.5,False),obs(.7,False),obs(1.5),obs(1.7)],
        }
        for name,data in traces.items():
            with self.subTest(name=name):
                a,b=self.seq(self.trace([cmd(0,'ask'),*data,tick(5.01)]),['ask_rest','ask_expired'])
                self.same_id([a,b])
        a,b=self.seq(self.trace([*nod(0),cmd(1,'ask'),tick(6)]),['ask_rest','ask_expired']); self.same_id([a,b])

    def test_long_closure_latch_and_manual_cooldown(self):
        closed=[obs(i*.25,True,True) for i in range(28)]
        a,b,c,d=self.seq(self.trace([*closed,cmd(7,'ask'),tick(12.01)]),['ask_rest','ask_expired','ask_rest','ask_expired'])
        self.same_id([a,b]); self.same_id([c,d]); self.assertNotEqual(a['interaction_id'],c['interaction_id'])
        self.assertAlmostEqual(a['t'],1.5)
        self.assertAlmostEqual(b['t']-a['t'],5)
        self.assertAlmostEqual(d['t']-c['t'],5)

    def test_physical_timers_advance_without_a_camera_or_frames(self):
        # 仅将单调虚拟时间向前推进；无需实际等待四次25分钟。
        records=[]; t=0
        for cycle in range(4):
            records+=[cmd(t,'start'),tick(t+1500),cmd(t+1500.01,'get_state')]; t+=1500+(900 if cycle==3 else 300)
            records += [tick(t)]; t+=1
        records += [cmd(t,'get_state')]
        levels=self.seq(self.trace(records),(['focus_started','focus_completed','break_started','state','break_finished']*4)+['state'])
        ids=[]
        for k in range(4):
            fs,fc,bs,s,bf=levels[k*5:k*5+5]; ids.append(self.same_id([fs,fc,bs,bf],'session_id'))
            self.assertEqual(s['payload']['phase'],'long_break' if k==3 else 'short_break')
            self.assertEqual(s['payload']['completed'],k+1)
        self.assertEqual(len(set(ids)),4); self.assertEqual(levels[-1]['payload']['phase'],'idle')

    def test_pause_resume_and_skip_credit(self):
        events=self.trace([cmd(0,'start'),cmd(10,'pause'),cmd(1000,'get_state'),cmd(1010,'resume'),cmd(1015,'skip'),cmd(2000,'get_state')]);
        a,p,s,r,k,end=self.seq(events,['focus_started','timer_paused','state','timer_resumed','timer_skipped','state']);
        self.same_id([a,p,r,k],'session_id'); self.assertTrue(s['payload']['paused']); self.assertAlmostEqual(s['payload']['remaining'],1490)
        self.assertEqual(end['payload']['completed'],0); self.assertEqual(end['payload']['phase'],'idle')

    def test_focus_micro_rest_preserves_remaining_and_auto_resumes(self):
        records=[cmd(0,'start'),cmd(10,'ask'),*nod(10.1),cmd(11,'get_state'),tick(31),cmd(31.1,'get_state')]
        fs,a,paused,rest,during,done,resumed,after=self.seq(self.trace(records),['focus_started','ask_rest','timer_paused','rest_started','state','rest_finished','timer_resumed','state'])
        self.same_id([fs,paused,resumed],'session_id'); self.same_id([a,rest,done]); self.assertTrue(during['payload']['paused']); self.assertFalse(after['payload']['paused'])
        self.assertEqual(during['payload']['completed'],0); self.assertEqual(after['payload']['completed'],0)
        self.assertAlmostEqual(done['t']-rest['t'],20); self.assertLess(abs(after['payload']['remaining']-during['payload']['remaining']),1)

    def test_stopping_during_micro_rest_never_resumes_user_timer(self):
        e=self.trace([cmd(0,'start'),cmd(1,'ask'),*nod(1.1),cmd(3,'stop'),tick(25),cmd(25.1,'get_state')]);
        names=[x['event'] for x in e]; self.assertEqual(names.count('rest_started'),1); self.assertEqual(names.count('timer_stopped'),1); self.assertNotIn('timer_resumed',names)
        self.assertEqual(e[-1]['payload']['phase'],'idle'); self.assertEqual(e[-1]['payload']['completed'],0)

    def test_formal_boundary_cancels_pending_invite_and_denies_new_one(self):
        e=self.trace([cmd(0,'start'),cmd(1499,'ask'),tick(1500),cmd(1500.1,'ask'),cmd(1501,'get_state')]);
        fs,a,expire,fc,br,err,state=self.seq(e,['focus_started','ask_rest','ask_expired','focus_completed','break_started','error','state']);
        self.same_id([a,expire]); self.same_id([fs,fc,br],'session_id'); self.assertEqual(expire['payload']['reason'],'phase_changed')
        self.assertIsNone(state['payload']['interaction']); self.assertEqual(state['payload']['phase'],'short_break')

    def test_same_time_stop_preempts_due_timer(self):
        seq=self.trace([cmd(0,'start'),tick(1500),cmd(1500,'stop'),cmd(1500.1,'get_state')]); fs,stop,state=self.seq(seq,['focus_started','timer_stopped','state']);
        self.same_id([fs,stop],'session_id'); self.assertEqual(state['payload']['completed'],0); self.assertEqual(state['payload']['phase'],'idle')

    def test_noninteraction_no_spurious_pet_or_cup(self):
        rec=[pointer(0,'down','click',200,180),pointer(.05,'up','click',200,180),
             pointer(1,'down','line',200,180),pointer(1.1,'move','line',270,180,.85),pointer(1.2,'up','line',320,180,1),
             cmd(3,'invite_cup')]
        cup=[{'class':'cup','box':[.5,.5,.2,.3],'confidence':.6}]
        rec += [obs(3.05+i*.1,cup_ready=True,cups=cup) for i in range(30)]
        rec += [tick(100)]
        a,b=self.seq(self.trace(rec),['cup_invited','cup_expired'],ignore=('cup_preparing','cup_progress')); self.same_id([a,b])

    def test_stroke_spin_and_invited_cup_have_distinct_outcomes(self):
        rec=[]
        for i,lx in enumerate([.40,.55,.40,.55,.40,.55,.40,.45]):
            rec.append(pointer(i*.12, 'down' if i==0 else 'up' if i==7 else 'move','pat',100+200*lx,180,lx))
        for i in range(25):
            angle=2*math.pi*i/24
            rec.append(pointer(2+i*.04,'down' if i==0 else 'up' if i==24 else 'move','circle',200+70*math.cos(angle),200+70*math.sin(angle),.5,.8,'body'))
        rec += [cmd(5,'invite_cup')]
        def cupobs(t,w,h):
            return obs(t,cup_ready=True,cups=[{'class':'cup','box':[.5,.5,w,h],'confidence':.6}])
        rec += [cupobs(t,.2,.3) for t in (5.05,5.15,5.25,5.35)]   # baseline
        rec += [cupobs(t,.3,.45) for t in (5.45,5.6,5.75,5.9,5.95)]  # enlarge + hold
        pat,spin,inv,cheers=self.seq(self.trace(rec),['pet_stroked','pet_spun','cup_invited','cup_cheers'],ignore=('cup_preparing','cup_progress')); self.same_id([inv,cheers]);
        for e,drag,reaction in [(pat,'pat','happy_tail_wag'),(spin,'circle','dizzy')]:
            self.assertEqual(e['payload']['drag_id'],drag); self.assertEqual(e['payload']['reaction'],reaction)
        self.assertEqual(cheers['payload']['reaction'],'clink_bowl')


if __name__=='__main__': unittest.main()
