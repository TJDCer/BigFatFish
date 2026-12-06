"""Deterministic, camera-independent interaction domain."""
from math import isfinite
from robot_activity import Activity
from fish_gestures import Cup, Pointer


def finite(x):
    return type(x) in (int,float) and isfinite(x)


class Engine:
    def __init__(self, config, clock):
        self.c,self.clock=config,clock
        self.pointer=Pointer(config)
        self.sensing,self.done=True,False
        self.phase,self.paused='idle',False
        self.deadline=self.session=self.micro_owner=None
        self.left=self.completed=self.nsid=self.niid=0
        self.kind=self.iid=self.iend=self.cup=None
        self.cool=self.last_time=0
        self.quiet_until=0
        self.events=[]
        self.activity_label='未知'
        self._reset_obs()

    def _reset_obs(self):
        self.activity=Activity(); self.activity.MAX_GAP=self.c['max_gap_seconds']
        self.last_obs=self.eye_since=self.nod_since=None
        self.latched=False; self.nod_step=0
        self.level_since=self.last_level=self.blink_at=None

    @property
    def cup_active(self):
        return self.kind in ('cup','cup_preparing') and self.sensing

    def _out(self,t,event,payload=None,*,iid=None,sid=None):
        e=dict(v=1,event=event,t=t,payload=payload or {})
        if iid is not None: e['interaction_id']=iid
        if sid is not None: e['session_id']=sid
        self.events.append(e)

    def _err(self,t,code,message):
        self._out(t,'error',dict(code=code,message=message))

    def _remaining(self,t):
        return self.left if self.paused else (max(0,self.deadline-t) if self.deadline is not None else 0)

    def snapshot(self,t):
        return dict(phase=self.phase,paused=self.paused,remaining=self._remaining(t),deadline=self.deadline,
                    completed=self.completed,session_id=self.session,interaction=self.kind,interaction_id=self.iid,
                    interaction_deadline=self.iend,nod_step=self.nod_step if self.kind=='ask' else None,
                    cooldown_until=self.cool,sensing=self.sensing,activity=self.activity_label,done=self.done)

    def _invite(self,t,kind,source):
        if self.kind or self.phase in ('short_break','long_break') or not self.sensing:
            if source=='manual': self._err(t,'unavailable','现在不能发起邀请：正在进行别的邀请、番茄休息中，或感知已暂停')
            return
        if source=='auto':
            if t<self.quiet_until:
                self._out(t,'ask_suppressed',dict(reason='quiet_after_correction',until=self.quiet_until))
                return
            if t<self.cool: return
        self.niid+=1; self.iid,self.kind=f'i{self.niid}',kind
        if kind=='ask':
            self.iend=t+self.c['ask_seconds']
            self.nod_step = int(self.last_level is not None and
                                t-self.last_level <= min(self.c['nod_baseline_seconds'], self.c['max_gap_seconds']))
            self.nod_since=self.blink_at=None
            self._out(t,'ask_rest',dict(source=source,deadline=self.iend,reaction='ask_rest'),iid=self.iid,sid=self.session)
        else:
            self.kind='cup_preparing'
            self.iend=t+self.c['cup_warmup_seconds']
            self.cup=Cup(self.c)
            self.cup_stage=None
            self._out(t,'cup_preparing',dict(source=source,deadline=self.iend),iid=self.iid,sid=self.session)

    def _clear_i(self):
        self.kind=self.iid=self.iend=self.cup=self.nod_since=None
        self.nod_step=0
        self.cup_stage=None

    def _end_i(self,t,reason,resume=False):
        if self.kind is None: return
        kind,iid=self.kind,self.iid
        self._out(t,{'ask':'ask_expired','rest':'rest_finished','cup':'cup_expired','cup_preparing':'cup_expired'}[kind],dict(reason=reason),iid=iid,sid=self.session)
        if kind in ('ask','rest'): self.cool=t+self.c['auto_cooldown_seconds']
        self._clear_i()
        if kind=='rest':
            if resume and self.phase=='focusing' and self.paused and self.micro_owner==(self.session,iid):
                self._resume(t,'micro_rest')
            self.micro_owner=None

    def _pause(self,t,reason):
        self.left=self._remaining(t); self.deadline=None; self.paused=True
        self._out(t,'timer_paused',dict(phase=self.phase,remaining=self.left,reason=reason),sid=self.session)

    def _resume(self,t,reason):
        self.deadline=t+self.left; self.left=0; self.paused=False
        self._out(t,'timer_resumed',dict(phase=self.phase,deadline=self.deadline,reason=reason),sid=self.session)

    def _idle(self):
        self.phase='idle'; self.paused=False; self.deadline=self.session=self.micro_owner=None; self.left=0

    def _formal_due(self,t):
        self._end_i(t,'phase_changed')
        if self.phase=='focusing':
            self.completed+=1
            self._out(t,'focus_completed',dict(completed=self.completed),sid=self.session)
            self.phase='long_break' if self.completed%self.c['long_break_every']==0 else 'short_break'
            self.deadline=t+self.c[self.phase+'_seconds']
            self._out(t,'break_started',dict(phase=self.phase,deadline=self.deadline),sid=self.session)
        else:
            self._out(t,'break_finished',dict(phase=self.phase,reason='elapsed'),sid=self.session)
            self._idle()

    def _advance(self,t,inclusive=True):
        # A late tick can span focus and the entire break. Emit their ORIGINAL times.
        while True:
            due=[d for d in (self.deadline,self.iend) if d is not None]
            if not due: break
            d=min(due)
            if d>t or (d==t and not inclusive): break
            if self.deadline==d: self._formal_due(d)
            else: self._end_i(d,'elapsed' if self.kind=='rest' else 'timeout',resume=True)

    def _activity(self,t,label):
        if label!=self.activity_label:
            self.activity_label=label
            self._out(t,'activity_changed',dict(activity=label))

    def _cmd(self,r,t):
        n=r.get('name'); v=r.get('value')
        if n=='get_state': self._out(t,'state',self.snapshot(t),sid=self.session)
        elif n in ('stop','quit','skip'):
            if n=='skip' and self.phase=='idle': return
            self._end_i(t,n)
            if self.phase!='idle': self._out(t,'timer_skipped' if n=='skip' else 'timer_stopped',dict(phase=self.phase,reason=n),sid=self.session)
            self._idle()
            if n=='quit':
                self.done=True; self.sensing=False; self._out(t,'bye')
        elif n=='start':
            if self.phase!='idle' or self.kind=='rest':
                self._err(t,'busy','Cannot start another focus session now'); return
            self._end_i(t,'phase_changed'); self.nsid+=1; self.session=f's{self.nsid}'; self.phase='focusing'
            self.deadline=t+self.c['focus_seconds']; self._out(t,'focus_started',dict(deadline=self.deadline),sid=self.session)
        elif n in ('pause','resume'):
            if self.phase=='idle': return
            self.micro_owner=None  # User control invalidates auto-resume.
            if n=='pause' and not self.paused: self._pause(t,'manual')
            elif n=='resume' and self.paused:
                if self.kind=='rest': self._end_i(t,'user_resumed')
                self._resume(t,'manual')
        elif n in ('ask','invite_cup'):
            self._invite(t,'ask' if n=='ask' else 'cup','manual')
        elif n=='not_now':
            if self.kind!='ask':
                self._err(t,'unavailable','现在没有可纠正的邀请：只有提问等待期间才能点「这次不打扰」'); return
            label = v.strip() if isinstance(v,str) and v.strip() else '未说明'
            self.quiet_until = t + self.c['correction_quiet_seconds']
            self.cool = max(self.cool, self.quiet_until)
            self._out(t,'ask_corrected',dict(reason='user_says_not_drowsy',label=label,
                                             quiet_until=self.quiet_until),iid=self.iid,sid=self.session)
            self._clear_i()
        elif n=='confirm_rest':
            if self.kind!='ask' or v!=self.iid:
                self._err(t,'unavailable','没有正在等待的休息邀请：可能已超时，请重新按 R'); return
            self._accept(t,'button')
        elif n in ('pause_sensing','resume_sensing'):
            enabled=n=='resume_sensing'
            if self.sensing==enabled: return
            self.sensing=enabled
            if self.kind in ('ask','cup','cup_preparing'): self._end_i(t,'sensing_changed')
            self._reset_obs(); self._activity(t,'未知'); self._out(t,'sensing_changed',dict(enabled=enabled))
        elif n=='calibrate':
            if v not in ('straight','down'): raise ValueError('calibrate value must be straight or down')
            if not self.sensing: self._err(t,'unavailable','感知已暂停：请先恢复感知再校准'); return
            if self.kind in ('ask','cup','cup_preparing'): self._end_i(t,'calibrate')
            self._reset_obs(); self._activity(t,'未知'); self._out(t,'calibration_requested',dict(pose=v))
        else: raise ValueError(f'Unknown command: {n!r}')

    def _accept(self,t,source):
        self.kind='rest'; self.iend=t+self.c['rest_seconds']
        if self.phase=='focusing' and not self.paused:
            self._pause(t,'micro_rest'); self.micro_owner=(self.session,self.iid)
        self._out(t,'rest_started',dict(deadline=self.iend,reaction='rest_together',source=source),iid=self.iid,sid=self.session)

    def _track_nod(self,t,up,closed,gap,dt):
        # Unknown/absent observations never count as a blink. A normal blink may
        # preserve completed steps, but contributes no pose or dwell evidence.
        if gap or up is None or closed is None:
            self.nod_step=0; self.nod_since=self.blink_at=None
        if up is None or closed is None: return
        if closed:
            self.nod_since=None
            if self.blink_at is None: self.blink_at=t
            if t-self.blink_at > self.c['nod_blink_seconds']: self.nod_step=0
            return
        if self.blink_at is not None and t-self.blink_at > self.c['nod_blink_seconds']:
            self.nod_step=0; self.nod_since=None
        after_blink=self.blink_at is not None
        self.blink_at=None
        if up is not (True,False,True)[self.nod_step]:
            self.nod_since=None
            return
        if self.nod_since is None:
            self.nod_since=t
            # At 2–5 FPS a natural dip can occupy a single observed frame.
            # Accept that dip only between an established baseline and a
            # subsequently sustained, open-eyed return; never infer it from a gap.
            if self.nod_step==1 and not gap and not after_blink and dt>=.2:
                self.nod_step=2; self.nod_since=None
            return
        if t-self.nod_since+1e-9 >= self.c['nod_stable_seconds']:
            self.nod_step+=1; self.nod_since=None
            if self.nod_step==3: self._accept(t,'nod')

    def _observe(self,r,t):
        if not self.sensing: return
        faces=r.get('faces'); up=r.get('up'); closed=r.get('closed'); yaw=r.get('yaw'); cup_ready=r.get('cup_ready')
        cups=r.get('cups')
        nod_up=r.get('nod_up',up)
        if type(faces) is not int or faces<0: raise ValueError('faces must be a nonnegative integer')
        if any(x is not None and type(x) is not bool for x in (up,closed,nod_up,cup_ready)): raise ValueError('up/closed/nod_up/cup_ready must be boolean or null')
        if yaw is not None and not finite(yaw): raise ValueError('yaw must be finite or null')
        if cups is None: cups=[]
        if not isinstance(cups,list) or any(not isinstance(c,dict) or c.get('class') not in ('cup','bottle','wine glass') or not(isinstance(c.get('box'),(list,tuple)) and len(c.get('box'))==4 and all(finite(v) and 0<=v<=1 for v in c.get('box'))) for c in cups):
            raise ValueError('cups must be a list of normalized container detections')
        if faces!=1: up=nod_up=closed=yaw=None
        gap=self.last_obs is None or t-self.last_obs>self.c['max_gap_seconds']
        dt=0 if self.last_obs is None else t-self.last_obs
        self.last_obs=t
        if gap or nod_up is not True or closed is not False:
            self.level_since=self.last_level=None
        if nod_up is True and closed is False:
            if self.level_since is None: self.level_since=t
            if t-self.level_since+1e-9 >= self.c['nod_stable_seconds']: self.last_level=t
        if gap or closed is not True: self.eye_since=None
        if closed is False: self.latched=False
        if closed is True and self.eye_since is None: self.eye_since=t
        elapsed=t-self.eye_since if self.eye_since is not None else 0
        self._activity(t,self.activity.update(t,faces,yaw,up,None if closed is None else (max(elapsed,1e-9) if closed else 0)))
        if self.kind=='ask':
            self._track_nod(t,nod_up,closed,gap,dt)
        elif self.kind=='cup_preparing':
            if cup_ready is True:
                self.kind='cup'
                self.iend=t+self.c['cup_invite_seconds']
                self._out(t,'cup_invited',dict(source='manual',deadline=self.iend,reaction='offer_bowl'),iid=self.iid,sid=self.session)
        if self.kind=='cup':
            result=self.cup.feed(cups,t)
            stage=getattr(self.cup,'stage',None)
            if stage and stage!=self.cup_stage:
                self.cup_stage=stage
                self._out(t,'cup_progress',dict(stage=stage),iid=self.iid,sid=self.session)
            if result:
                self._out(t,'cup_cheers',dict(reaction='clink_bowl'),iid=self.iid,sid=self.session); self._clear_i()
        if closed is True and elapsed+1e-9>=self.c['closed_seconds'] and not self.latched:
            self.latched=True; self._invite(t,'ask','auto')

    def handle(self,record):
        self.events=[]
        if self.done: return self.events
        t=self.clock()
        if not finite(t) or t<self.last_time: raise ValueError('clock must be finite, monotonic and relative')
        self.last_time=t
        if not isinstance(record,dict): self._advance(t); self._err(t,'invalid_record','Expected object'); return self.events
        typ=record.get('type'); priority=typ=='cmd' and record.get('name') in ('stop','quit')
        self._advance(t,not priority)
        try:
            if typ=='tick': pass
            elif typ=='cmd': self._cmd(record,t)
            elif typ=='obs': self._observe(record,t)
            elif typ=='pointer':
                result=self.pointer.feed(record,t)
                if result:
                    name,data=result; self.niid+=1
                    self._out(t,name,dict(data,quiet=self.phase=='focusing'),iid=f'i{self.niid}',sid=self.session)
            else: raise ValueError(f'Unknown record type: {typ!r}')
        except (ValueError,TypeError,KeyError) as e:
            self._err(t,'invalid_record',str(e))
        return self.events
