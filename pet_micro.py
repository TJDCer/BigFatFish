"""Presentation-only micro interactions. No recognition, commands or device access."""
import itertools
import math

class Micro:
    ids=itertools.count(1)
    FEATURES=('pointer','hover','tap','drag','persona')
    def __init__(self,clock,link,cfg):
        self.clock,self.link=clock,link
        self.enabled=False;self.cfg={};self.track=None;self.capture=None
        self.hover_at=None;self.hover_pos=None;self.hover_done=False;self.hover_line=False
        self.said={};self.line='';self.line_until=0;self.clip=None;self.until=0
        self.kind=None;self.speed=1.;self.impulse=None;self.edge_until=0
        self.configure(cfg)

    def on(self,key):return self.enabled and self.cfg.get('micro_'+key,True)

    def configure(self,cfg):
        """Switches clear only local effects; no semantic backend commands are sent."""
        enabled=bool(cfg.get('micro',True))
        if self.track and (not enabled or not cfg.get('micro_pointer',True)):self.cancel()
        self.cfg=dict(cfg);self.enabled=enabled
        if not enabled:
            self.clip=self.kind=None;self.line='';self.impulse=None;self.speed=1.
            self.hover_at=None;self.edge_until=0

    def record(self,action,screen,rect,target='pet',allowed=True):
        """Forward raw window-local samples, never announce a stroke or spin success."""
        if not self.enabled:return False
        now=self.clock()
        if action=='down':
            self.cancel()
            x,y,w,h=rect
            self.capture=target
            self.track=dict(id=f'm{next(self.ids)}',target=target,start=tuple(screen),
                            last=tuple(screen),prev=tuple(screen),t=now,prev_t=now,
                            center=[x+w/2,y+h/2],size=[w,h],moved=False,sent=bool(allowed and self.on('pointer')))
        d=self.track
        if not d or d['target']!=target:return True
        if action=='move':
            d['moved'] |= math.dist(screen,d['start'])>4
            d['prev'],d['prev_t']=d['last'],d['t'];d['last'],d['t']=tuple(screen),now
        x,y,w,h=rect;lx,ly=(screen[0]-x)/w,(screen[1]-y)/h
        hit=('head' if ly<.4 else 'body') if 0<=lx<=1 and 0<=ly<=1 else 'outside'
        rec=dict(action=action,drag_id=d['id'])
        if action!='cancel':
            rec.update(screen=list(screen),local=[lx,ly],hit=hit)
            if action=='down':rec.update(center=d['center'],size=d['size'])
        if d['sent']:
            try:self.link.pointer(**rec)
            except (OSError,RuntimeError):d['sent']=False
        if action in ('up','cancel'):
            self.track=None;self.capture=None
        return True

    def cancel(self):
        """Lost capture ends a stream once, so a later up cannot complete stale gestures."""
        d=self.track
        if d:
            if d['sent']:
                try:self.link.pointer(action='cancel',drag_id=d['id'])
                except (OSError,RuntimeError):pass
            self.track=None;self.capture=None
        return d

    def hover(self,pos,inside,busy=False):
        """A quiet 0.6s dwell looks back; leaving clears feedback and never steals focus/rest."""
        now=self.clock()
        if not self.on('hover') or not inside or busy or self.track:
            self.hover_at=None;self.hover_done=False
            if self.kind=='hover':self.clip=self.kind=None
            if self.hover_line:self.line='';self.hover_line=False
            self.hover_pos=None;return
        if self.hover_pos is None or math.dist(pos,self.hover_pos)>2:
            self.hover_at=now;self.hover_pos=tuple(pos)
        if self.hover_at is None:self.hover_at=now
        if not self.hover_done and now-self.hover_at>=.6:
            self.hover_done=True;self.effect('hover','peek',1.6)
            for text in ('我在这里。','在看我吗？','陪你待一会儿。'):
                if now-self.said.get(text,-1000)>=60:
                    self.line=text;self.line_until=now+3;self.said[text]=now;self.hover_line=True;break

    def effect(self,kind,clip,seconds):
        self.kind,self.clip,self.until=kind,clip,self.clock()+seconds

    def release(self,d,screen,busy=False):
        """Only unmoved taps get a playful visual; backend still owns pet_stroked."""
        if not d:return
        moved=d['moved'] or math.dist(screen,d['start'])>4
        if self.on('tap') and not moved and not busy:
            self.effect('tap','cheer',.7)
        elif self.on('drag') and moved and not busy:
            dt=d['t']-d['prev_t']
            if dt>0:
                dx=(d['last'][0]-d['prev'][0])/dt
                dy=(d['last'][1]-d['prev'][1])/dt
                n=math.hypot(dx,dy)
                a=min(24,n*.025)
                if n:self.impulse=(self.clock(),dx/n*a,dy/n*a)
        self.hover_at=None

    def double(self,busy=False):
        """Double tap is only a dizzy visual, not a fabricated backend spin."""
        if self.on('tap') and not busy:self.effect('double','dizzy',.9)

    def dragging(self,dx,busy=False):
        """Direction selects existing walk frames; no extra recognition or asset is introduced."""
        if self.on('drag') and not busy:
            self.effect('drag','walk_left' if dx<0 else 'walk_right',.15)

    def edge(self):
        """A brief 4% squash softens a boundary; logical hit geometry stays unchanged."""
        if self.on('drag'):self.edge_until=self.clock()+.16

    def event(self,e,busy=False):
        """Persona changes playback/retreat only; invitation state and frequency stay untouched."""
        if not self.on('persona'):return
        p=e.get('payload') or {};n=e.get('event')
        if n=='persona_mood':
            a=p.get('arousal',(p.get('mood') or {}).get('arousal',.4))
            if isinstance(a,(float,int)) and math.isfinite(a):self.speed=max(.8,min(1.3,.8+.5*a))
        elif n=='persona_gesture' and p.get('gesture')=='step_back' and not busy:
            self.effect('retreat','wait',min(3,max(.1,float(p.get('seconds',1)))))
            self.impulse=(self.clock(),-12,0)

    def frame(self,busy=False):
        """Return presentation parameters, never mutate the brain or consume random actions."""
        now=self.clock();offset=(0.,0.);sy=1.
        if self.enabled and self.impulse and not busy:
            start,dx,dy=self.impulse;t=(now-start)/.36
            if 0<=t<=1:
                f=math.sin(math.pi*t)*(1-.25*t);offset=(dx*f,dy*f)
            elif t>1:self.impulse=None
        if self.on('drag') and now<self.edge_until:sy=.96 if now<self.edge_until-.08 else 1.
        return dict(clip=self.clip if self.enabled and now<self.until and not busy else None,
                    line=self.line if self.enabled and now<self.line_until and not busy else '',
                    speed=self.speed if self.on('persona') else 1.,offset=offset,sy=sy)
