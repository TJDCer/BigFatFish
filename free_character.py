"""Independent transparent character; movement never moves the control panel."""
import math
import tkinter as tk
from PIL import Image, ImageTk
import glass_win as gw

class FreeCharacter:
    def __init__(self, owner):
        self.owner=owner;self.root=tk.Toplevel(owner.root)
        self.root.title('大肥鱼 · 自由角色');self.root.overrideredirect(True)
        self.root.attributes('-topmost',owner.cfg['pin']);self.root.configure(bg='#010203')
        self.size=max(80,int(176*owner.scale));self.root.geometry(f'{self.size}x{self.size}')
        self.layer=gw.LayeredWindow(self.root) if gw.IS_WIN and not owner.headless else None
        self.label=None
        if self.layer is None:
            if gw.IS_WIN:self.root.wm_attributes('-transparentcolor','#010203')
            self.label=tk.Label(self.root,bg='#010203',bd=0);self.label.pack()
        self.x=float(owner.x-self.size);self.y=float(owner.y)
        self.drag=None;self.last=owner.clock();self.next_walk=self.last+5;self.walk_until=0
        self.velocity=(0,0);self.closed=False;self.photo=None;self.frame_key=None
        for widget in (self.root,):
            widget.bind('<ButtonPress-1>',self.down)
            widget.bind('<B1-Motion>',self.move)
            widget.bind('<ButtonRelease-1>',self.up)
            widget.bind('<Double-Button-1>',self.double)
            widget.bind('<Motion>',self.hover)
            widget.bind('<Leave>',self.leave)
            widget.bind('<FocusOut>',self.cancel)
            widget.bind('<Unmap>',self.cancel)
            widget.bind('<Button-3>',self.popup)
        self.place(self.x,self.y)

    def place(self,x,y):
        l,t,r,b=gw.virtual_screen();s=self.size
        if self.owner.micro.on('drag') and (x<l or x>r-s or y<t or y>b-s):self.owner.micro.edge()
        self.x=float(min(max(x,l),max(l,r-s)));self.y=float(min(max(y,t),max(t,b-s)))
        if self.layer is None:self.root.geometry(f'+{int(self.x)}+{int(self.y)}')
        self.frame_key=None

    def pointer(self,action,e):
        d=self.drag
        if self.owner.micro.enabled:
            mf=self.owner.micro.frame(self.owner.micro_busy());dx,dy=mf['offset']
            self.owner.micro.record(action,(e.x_root,e.y_root),(self.x+dx,self.y+dy,self.size,self.size),'free',self.owner.gesture_mode())
            return
        if not d or not d['gesture']:return
        if not (self.owner.brain.online and self.owner.brain.sensor):return
        lx,ly=e.x/self.size,e.y/self.size
        hit=('head' if ly<.4 else 'body') if 0<=lx<=1 and 0<=ly<=1 else 'outside'
        rec=dict(action=action,drag_id=d['id'])
        if action!='cancel':
            rec.update(hit=hit,local=[lx,ly],screen=[e.x_root,e.y_root])
            if action=='down':rec.update(center=[self.x+self.size/2,self.y+self.size/2],size=[self.size,self.size])
        self.owner.link.pointer(**rec)

    def down(self,e):
        self.drag=dict(x=e.x_root,y=e.y_root,wx=self.x,wy=self.y,
                       gesture=bool(e.state & 1),id=f'free{int(self.owner.clock()*1000)}')
        self.walk_until=0;self.pointer('down',e)
        if self.owner.micro.enabled:
            try:self.root.grab_set()
            except tk.TclError:self.cancel()

    def move(self,e):
        if not self.drag:return
        if self.owner.micro.enabled and not self.drag['gesture']:self.pointer('move',e)
        self.owner.micro.dragging(e.x_root-self.drag['x'],self.owner.micro_busy())
        if self.drag['gesture']:self.pointer('move',e)
        else:self.place(self.drag['wx']+e.x_root-self.drag['x'],self.drag['wy']+e.y_root-self.drag['y'])

    def up(self,e):
        d=self.owner.micro.track
        gesture=self.drag and self.drag['gesture']
        self.pointer('up',e)
        if self.owner.micro.enabled:
            self.owner.micro.release(d,(e.x_root,e.y_root),self.owner.micro_busy() or bool(gesture))
            try:self.root.grab_release()
            except tk.TclError:pass
        self.drag=None;self.next_walk=self.owner.clock()+6

    def hover(self,e):
        self.owner.micro.hover((e.x_root,e.y_root),True,self.owner.micro_busy())

    def leave(self,e):self.owner.micro.hover((e.x_root,e.y_root),False,self.owner.micro_busy())

    def cancel(self,e=None):
        if not self.owner.micro.enabled:return
        if self.owner.micro.capture=='free':self.owner.micro.cancel()
        self.drag=None
        try:self.root.grab_release()
        except tk.TclError:pass

    def double(self,e):
        if self.owner.micro.enabled:self.owner.micro.double(self.owner.micro_busy())
        self.owner.show_panel()

    def popup(self,e):
        menu=tk.Menu(self.root,tearoff=False)
        menu.add_command(label='打开控制面板',command=self.owner.show_panel)
        menu.add_command(label='隐藏控制面板',command=self.owner.root.withdraw)
        menu.add_command(label='停止散步' if self.owner.cfg['roam'] else '开始散步',command=lambda:self.owner._setting('set_roam'))
        menu.add_command(label='回到界面里',command=lambda:self.owner._setting('set_free'))
        menu.add_command(label='微交互：开' if self.owner.micro.enabled else '微交互：关',command=lambda:self.owner._setting('set_micro'))
        menu.add_separator();menu.add_command(label='退出',command=self.owner.close)
        try:menu.tk_popup(e.x_root,e.y_root)
        finally:menu.grab_release()

    def wave(self,dx,dy,now):
        if self.drag:return
        self.velocity=(dx*360,dy*360);self.walk_until=now+.8;self.next_walk=now+6

    def tick(self,now,frame):
        dt=min(.08,max(0,now-self.last));self.last=now
        owner=self.owner
        if not self.drag and not owner.brain.paused:
            if owner.cfg['roam'] and now>=self.next_walk and owner.brain.logical_state(now)=='idle':
                angle=owner.brain.rng.uniform(0,math.tau)
                self.velocity=(math.cos(angle)*48,math.sin(angle)*48)
                self.walk_until=now+2;self.next_walk=now+owner.brain.rng.uniform(7,12)
            if now<self.walk_until:self.place(self.x+self.velocity[0]*dt,self.y+self.velocity[1]*dt)
        micro=owner.micro;mf=micro.frame(owner.micro_busy())
        if micro.track and micro.capture=='free':
            try:
                if self.root.grab_current()!=self.root:self.cancel()
            except tk.TclError:self.cancel()
        key=(id(frame),int(self.x),int(self.y),repr(mf))
        if key!=self.frame_key:
            self.frame_key=key;im=frame.resize((self.size,self.size),Image.Resampling.LANCZOS)
            if mf['clip']=='walk_left':
                from PIL import ImageOps
                im=ImageOps.mirror(im)
            if mf['sy']!=1:
                squashed=im.resize((self.size,int(self.size*mf['sy'])),Image.Resampling.LANCZOS)
                im=Image.new('RGBA',(self.size,self.size));im.alpha_composite(squashed,(0,self.size-squashed.height))
            if mf['line']:
                from PIL import ImageDraw
                import glass_kit as K
                draw=ImageDraw.Draw(im);draw.rounded_rectangle((3,self.size-28,self.size-3,self.size-2),radius=10,fill=(12,42,58,245))
                from PIL import ImageFont
                font=K._system_font('ui',12*owner.scale)
                draw.text((self.size/2,self.size-15),mf['line'],font=font,fill=(240,252,255),anchor='mm')
            dx,dy=mf['offset']
            l,t,r,b=gw.virtual_screen()
            draw_x=min(max(self.x+dx,l),max(l,r-self.size));draw_y=min(max(self.y+dy,t),max(t,b-self.size))
            if self.layer:self.layer.present(im,int(draw_x),int(draw_y))
            else:
                self.photo=ImageTk.PhotoImage(im,master=self.root);self.label.configure(image=self.photo)
        return now<self.walk_until

    def close(self):
        if self.closed:return
        self.closed=True
        self.cancel()
        if self.layer:self.layer.close()
        self.root.destroy()
