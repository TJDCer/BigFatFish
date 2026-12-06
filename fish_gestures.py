"""Local gesture detectors, with deterministic caller-supplied timestamps."""
from math import atan2, degrees, dist, hypot, isfinite
from collections import deque

GESTURE_DEFAULTS = {
 'pointer_gap_s':.45, 'pointer_cooldown_s':.8,
 'stroke_hold_s':.45, 'stroke_leg_local_frac':.07, 'stroke_reversals_count':2,
 'stroke_max_local_frac':.36, 'stroke_max_screen_size_frac':.42,
 'spin_radius_size_frac':.15, 'spin_step_deg':95., 'spin_turn_deg':300.,
 'spin_coherence_ratio':.85, 'spin_window_s':1.2,
 'cup_gap_s':.6, 'cup_baseline_s':.18, 'cup_hold_s':.25, 'cup_missing_s':.6,
 'cup_grow_frac':.08, 'cup_move_frac':.35,
}


def point(p,name,normalized=False):
    if not isinstance(p,(list,tuple)) or len(p)!=2 or any(type(a) not in (float,int) or not isfinite(a) for a in p):
        raise ValueError(f'{name}: expected two finite numbers')
    if normalized and not all(0<=a<=1 for a in p): raise ValueError(f'{name}: expected [0,1] coordinates')
    return tuple(p)


class Pointer:
    def __init__(self,config):
        self.c={**GESTURE_DEFAULTS,**config}; self.drag=None; self.ready=float('-inf')

    def _angle(self,p):
        x,y=p[0]-self.center[0],p[1]-self.center[1]
        if hypot(x,y)>=self.size*self.c['spin_radius_size_frac']: return degrees(atan2(y,x))

    def feed(self,record,t):
        c=self.c; action=record.get('action'); drag=record.get('drag_id')
        if not isinstance(drag,str) or not drag or action not in ('down','move','up','cancel'): raise ValueError('invalid action/drag_id')
        if action=='cancel':
            if drag==self.drag: self.drag=None
            return None
        p=point(record.get('screen'),'screen'); hit=record.get('hit')
        if hit not in ('head','body','outside'): raise ValueError('invalid hit')
        q=point(record.get('local'),'local',hit!='outside')
        if action=='down':
            center=point(record.get('center'),'center'); size=min(point(record.get('size'),'size'))
            if size<=0: raise ValueError('size must be positive')
            if self.drag is not None or hit=='outside': return None
            self.center,self.size,self.drag=center,size,drag
            self.p0,self.q0=p,q; self.start=self.last=t; self.consumed=t<self.ready
            self.angle=self._angle(p); self.steps=deque()
            self.stroke=hit=='head'; self.axis=None; self.sign=0; self.extreme=0.; self.rev=0
            return None
        if drag!=self.drag: return None
        if action=='up': self.drag=None
        if self.consumed: return None
        if t<self.last or t-self.last>c['pointer_gap_s']:
            self.consumed=True; return None
        angle=self._angle(p)
        if angle is None or self.angle is None: self.steps.clear()
        else:
            delta=(angle-self.angle+180)%360-180
            if abs(delta)>c['spin_step_deg']: self.steps.clear()
            else: self.steps.append((self.last,delta))
        while self.steps and t-self.steps[0][0]>c['spin_window_s']: self.steps.popleft()
        self.last=t; self.angle=angle; event=None
        net=sum(d for _,d in self.steps); total=sum(abs(d) for _,d in self.steps)
        if total and abs(net)>=c['spin_turn_deg'] and abs(net)/total>=c['spin_coherence_ratio']:
            event=('pet_spun',dict(drag_id=drag,direction='clockwise' if net>0 else 'counterclockwise',reaction='dizzy'))
        if hit!='head' or dist(q,self.q0)>c['stroke_max_local_frac'] or dist(p,self.p0)>self.size*c['stroke_max_screen_size_frac']:
            self.stroke=False
        if self.stroke:
            leg=c['stroke_leg_local_frac']
            if self.axis is None:
                axis=max((0,1),key=lambda i:abs(q[i]-self.q0[i])); delta=q[axis]-self.q0[axis]
                if abs(delta)>=leg: self.axis,self.sign,self.extreme=axis,1 if delta>0 else -1,q[axis]
            else:
                x=q[self.axis]; change=(x-self.extreme)*self.sign
                if change>0: self.extreme=x
                elif change<=-leg:
                    self.sign=-self.sign; self.extreme=x; self.rev+=1
            if event is None and self.rev>=c['stroke_reversals_count'] and t-self.start>=c['stroke_hold_s']:
                event=('pet_stroked',dict(drag_id=drag,reaction='happy_tail_wag'))
        if event: self.ready=t+c['pointer_cooldown_s']; self.consumed=True
        return event


class Cup:
    """Detect one drinking container being brought closer to the camera.

    feed() receives a list of normalized detection candidates
    [{'class': 'cup'|'bottle'|'wine glass', 'box':[cx,cy,w,h], 'confidence': float}]
    or an empty list when nothing is seen. A single stable container establishes
    a baseline area; the same container (same class, spatially continuous) must
    then grow by ``cup_grow_frac`` and hold that enlarged state for ``cup_hold_s``.
    Brief missing observations are tolerated but contribute no hold time.
    """
    def __init__(self,config):
        self.c={**GESTURE_DEFAULTS,**config}
        self.done=False
        self.last=None
        self._reset()

    def _reset(self):
        self.cls=None
        self.center=None
        self.baseline_area=None
        self.baseline_since=None
        self.baseline_ready=False
        self.enlarged_since=None
        self.missing_since=None
        self.stage='baseline'

    @staticmethod
    def _area(box):
        w,h=box[2],box[3]
        return max(w*h,1e-9)

    def _pick(self,cups):
        if not cups:
            return None
        if self.cls is None:
            return max(cups,key=lambda c:c['confidence'])
        same=[c for c in cups if c['class']==self.cls]
        if not same:
            return None
        cx,cy=self.center
        return min(same,key=lambda c:dist((c['box'][0],c['box'][1]),(cx,cy)))

    def feed(self,cups,t):
        if self.done: return None
        c=self.c
        if self.last is not None and (t<self.last or t-self.last>c['cup_gap_s']):
            self._reset()
        self.last=t
        cand=self._pick(cups)
        if cand is None:
            if self.missing_since is None: self.missing_since=t
            if t-self.missing_since>c['cup_missing_s']:
                # 丢失太久：清掉基线，但阶段仍是 missing。画面里没有容器时不该提示“让容器稳一下”。
                since=self.missing_since
                self._reset()
                self.missing_since=since
            else:
                self.enlarged_since=None
            self.stage='missing'
            return None
        self.missing_since=None
        center=(cand['box'][0],cand['box'][1])
        area=self._area(cand['box'])
        if self.cls is None or cand['class']!=self.cls or self.center is None or dist(center,self.center)>c['cup_move_frac']:
            self.cls=cand['class']; self.center=center
            self.baseline_since=t; self.baseline_ready=False
            self.baseline_area=area; self.enlarged_since=None
            self.stage='baseline'
            return None
        self.center=center
        if not self.baseline_ready:
            if t-self.baseline_since+1e-9>=c['cup_baseline_s']:
                self.baseline_ready=True
                self.baseline_area=area
                self.stage='tracking'
            return None
        if area>=self.baseline_area*(1+c['cup_grow_frac']):
            if self.enlarged_since is None: self.enlarged_since=t
            self.stage='enlarged'
            if t-self.enlarged_since+1e-9>=c['cup_hold_s']:
                self.done=True
                return True
        else:
            self.enlarged_since=None
            self.stage='tracking'
        return None
