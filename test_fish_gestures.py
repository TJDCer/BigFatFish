"""Deterministic tests for the local detectors and their transport fixtures."""
import json
import math
from pathlib import Path
import unittest
from fish_gestures import Pointer, Cup

ROOT = Path(__file__).resolve().parent

def records(name):
    return [json.loads(s) for s in (ROOT/'replays'/name).read_text(encoding='utf-8').splitlines()]

def run_pointer(seq, config=None):
    pointer=Pointer(config or {})
    return [out for r in seq if (out:=pointer.feed(r,r['t'])) is not None]

def run_cup(seq):
    cup=Cup({})
    return [t for t,cups in seq if cup.feed(cups,t) is True]

def det(cx=.5,cy=.5,w=.2,h=.3,cls='cup',conf=.6):
    return [{'class':cls,'box':[cx,cy,w,h],'confidence':conf}]

class Gestures(unittest.TestCase):
    def test_replay_output(self):
        self.assertEqual(run_pointer(records('gestures.jsonl')),[('pet_stroked',{'drag_id':'stroke','reaction':'happy_tail_wag'}),('pet_spun',{'drag_id':'spin','direction':'clockwise','reaction':'dizzy'})])

    def test_spin_direction_and_negative_cases(self):
        seq=[r for r in records('gestures.jsonl') if r['drag_id']=='spin']
        for r in seq:r['screen'][1]=400-r['screen'][1]
        self.assertEqual(run_pointer(seq),[('pet_spun',{'drag_id':'spin','direction':'counterclockwise','reaction':'dizzy'})])
        centered=[dict(r,screen=[200+.1*(r['screen'][0]-200),200+.1*(r['screen'][1]-200)]) for r in seq]
        self.assertEqual(run_pointer(centered),[])
        slow=[dict(r,t=r['t']*5) for r in seq]; self.assertEqual(run_pointer(slow),[])
        shake=[dict(r,screen=[170 if i%2 else 230,160]) for i,r in enumerate(seq)]
        self.assertEqual(run_pointer(shake),[])

    def test_hover_wrong_id_cancel_gap(self):
        seq=[r for r in records('gestures.jsonl') if r['drag_id']=='stroke']
        self.assertEqual(run_pointer(seq[1:]),[])
        self.assertEqual(run_pointer([seq[0]]+[dict(r,drag_id='other') for r in seq[1:]]),[])
        self.assertEqual(run_pointer(seq[:2]+[dict(type='pointer',t=1.2,action='cancel',drag_id='stroke')]+seq[2:]),[])
        self.assertEqual(run_pointer(seq[:2]+[dict(r,t=r['t']+1) for r in seq[2:]]),[])

    def test_invalid_coordinates(self):
        r=records('gestures.jsonl')[0]
        for key,value in [('screen',[None,None]),('local',[2,0]),('center',[float('nan'),0]),('size',[0,0])]:
            with self.subTest(key=key),self.assertRaises(ValueError): Pointer({}).feed(dict(r,**{key:value}),0)

    def test_cup_stationary_or_shrink_never_succeeds(self):
        self.assertEqual(run_cup([(i/10,det(w=.2,h=.3)) for i in range(40)]),[])
        self.assertEqual(run_cup([(i/10,det(w=.3-i*.004,h=.4)) for i in range(40)]),[])

    def test_cup_baseline_grow_hold_success(self):
        seq=[(0.,det(w=.2,h=.3)),(.11,det(w=.2,h=.3)),(.22,det(w=.2,h=.3)),
             (.33,det(w=.3,h=.45)),(.5,det(w=.3,h=.45)),(.7,det(w=.3,h=.45)),(.83,det(w=.3,h=.45))]
        self.assertEqual(run_cup(seq),[.7])

    def test_cup_grow_then_shrink_restarts_hold(self):
        base=[(0.,det(w=.2,h=.3)),(.11,det(w=.2,h=.3)),(.22,det(w=.2,h=.3))]
        grow=det(w=.3,h=.45); flat=det(w=.2,h=.3)
        seq=base+[(.33,grow),(.5,flat),(.7,grow),(.83,grow)]
        self.assertEqual(run_cup(seq),[])
        self.assertEqual(run_cup(seq+[(1.,grow)]),[1.])

    def test_cup_missing_resets_hold_and_class_switch_resets_baseline(self):
        base=[(0.,det(w=.2,h=.3)),(.11,det(w=.2,h=.3)),(.22,det(w=.2,h=.3))]
        grow=[(.33,det(w=.3,h=.45)),(.5,det(w=.3,h=.45))]
        # A gap in the middle of the hold restarts it; the short hold after the gap cannot succeed.
        seq=base+grow+[(.6,[]),(.9,det(w=.3,h=.45))]
        self.assertEqual(run_cup(seq),[])
        self.assertEqual(run_cup(seq+[(1.2,det(w=.3,h=.45))]),[1.2])
        # Switching to another container class starts a new baseline, never success.
        self.assertEqual(run_cup(base+[(.33,det(cls='bottle',w=.2,h=.3)),(.5,det(cls='bottle',w=.2,h=.3))]),[])

    def test_cup_stage_stays_missing_while_nothing_is_seen(self):
        cup=Cup({})
        stages=[]
        for i in range(30):                      # 3 秒内始终没有容器
            cup.feed([],i*.1)
            stages.append(cup.stage)
        self.assertEqual(set(stages),{'missing'})
        # 容器出现后重新从 baseline 开始，丢失太久后的旧基线不会被沿用。
        cup.feed(det(w=.2,h=.3),3.1)
        self.assertEqual(cup.stage,'baseline')
        self.assertFalse(cup.baseline_ready)

    def test_cup_baseline_is_discarded_after_long_absence(self):
        base=[(0.,det(w=.2,h=.3)),(.11,det(w=.2,h=.3)),(.22,det(w=.2,h=.3))]
        gone=[(t/10,[]) for t in range(3,15)]                       # 1.2 秒没有容器
        back=[(1.5,det(w=.3,h=.45)),(1.61,det(w=.3,h=.45)),(1.8,det(w=.3,h=.45)),(2.0,det(w=.3,h=.45))]
        # 回来时容器已经更大，但基线必须重建，不能把「回来」当成「变大」而误判碰杯。
        self.assertEqual(run_cup(base+gone+back),[])

if __name__=='__main__': unittest.main()
