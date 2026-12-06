"""大肥鱼 · 摄像头联动版（玻璃界面）。

窗口是逐像素透明的分层窗口：角色和玻璃卡片由 PIL 合成后交给系统显示，
鼠标、键盘事件仍由 Tk 接收。启动时不开摄像头，点击右上角「感知」才会启动后端。
"""
import argparse
import os
import random
import math
from time import time
import sys
import tempfile
import tkinter as tk
from pathlib import Path
from functools import lru_cache
from time import monotonic

import glass_win as gw

if sys.platform == 'win32':
    gw.enable_dpi_awareness()          # 必须早于创建任何 Tk 窗口

from PIL import Image, ImageTk

try:
    from 表情包桌宠 import ASSETS, load_clip
    from pet_log import SessionLog, FocusTracker
    import glass_ui as ui
    import pet_brain as brain_mod
    import pet_settings
except Exception as exc:  # 缺库时给出中文提示，而不是只闪一段英文报错
    from tkinter import messagebox
    _hint = tk.Tk()
    _hint.withdraw()
    messagebox.showerror('大肥鱼', f'缺少运行组件：{exc}\n\n请先在项目目录运行：\n'
                         f'python -m pip install pillow\n\n如果提示持续出现，请把这段文字发给开发者。')
    raise SystemExit(1)

CREDITS = """动作：YunYueSama
https://github.com/YunYueSama/codex-deepseek-pet
整理：wedfkewn/blue-fat-fish-meme-pack
完整许可：meme_resources/LICENSES/

阅读、打字、餐盘等为 troodon/dsh-big-fat-fish-girl 图集裁帧，本地预览。
代码 Unlicense 不覆盖角色美术。
详见 action_packs/dsh-fish/ASSET_LICENSE.md。"""

POLL_MS, ANIM_MS = 60, 33
SKIN_OVERRIDE = None
MICRO_OVERRIDE = None
CLIP_PX = 256                          # 动画帧的原始边长


def exists(path):
    return (ASSETS / path).is_file()


@lru_cache(maxsize=24)
def load_frames(path):
    """读取一个动作的全部帧，转成带透明通道的 RGBA 与每帧时长（毫秒）。"""
    frames, times = [], []
    with Image.open(ASSETS / path) as im:
        for i in range(getattr(im, 'n_frames', 1)):
            im.seek(i)
            frames.append(im.convert('RGBA').copy())
            times.append(max(20, int(im.info.get('duration', 100))))
    return frames, times


class Pet:
    """窗口外壳：把 Brain 生成的内容画成玻璃界面，转发鼠标键盘，管理拖动、折叠和吸边。"""

    def __init__(self, root, link, clock=monotonic, rng=None, log_dir=None, settings_path=None,
                 headless=False):
        self.root, self.link, self.clock = root, link, clock
        self.headless = headless
        self.settings_path = settings_path or pet_settings.PATH
        self.cfg = pet_settings.load(self.settings_path) if settings_path != '' else dict(pet_settings.DEFAULTS)
        if MICRO_OVERRIDE is not None:self.cfg['micro']=MICRO_OVERRIDE
        from pet_micro import Micro
        self.micro=Micro(clock,link,self.cfg)
        self.log = SessionLog(log_dir, clock)
        self.focus = FocusTracker(self.log, clock)
        self.brain = brain_mod.Brain(clock, rng or random.Random(), self.focus)
        import skin_manager
        from fish_runtime import user_dir
        self.skin_path = (Path(settings_path).parent if settings_path else user_dir()) / 'skin_state.json'
        self.skin_warned = False
        self.skin_data, warning = skin_manager.load(SKIN_OVERRIDE or skin_manager.restore(self.skin_path))
        self.cfg['skin'] = self.skin_data['name']
        self.brain.apply_cfg(self.cfg)
        if warning:
            self.brain.say(warning, 'warn', 10)
            self.skin_warned = True
        self.brain.stats_dir = self.log.dir
        from pet_runtime import PersonaRuntime
        from pet_cognition import Brain as Cognition
        from fish_runtime import user_dir
        self.companion = PersonaRuntime(base_dir=user_dir(), now=time, wall=time, persist=not headless)
        self.cognition = None if headless else Cognition(base_dir=user_dir(), now=time, shadow=True)
        if self.cognition:
            self.cognition.consolidate()
        self.feedback_at = -100.0
        self.companion_tick = self.clock()
        self.companion_state = self.companion.snapshot()
        self.micro.event({'event':'persona_mood','payload':self.companion_state['mood']})
        self.scale = gw.dpi_scale() if sys.platform == 'win32' else 1.0
        self.closed = False
        self.hot = self.down = None
        self.hits, self.tip = [], ''
        self.drag = {}
        self.clip = None
        self.frames = self.times = None
        self.index, self.next_frame = 0, 0.0
        self.sig = None
        self.ui_key = None
        self.dark, self.dark_checked = False, -99.0
        self.refresh_theme(force=True)
        self.last_image = None
        self.job = None
        self.t0 = clock()

        root.title('大肥鱼')
        root.overrideredirect(True)
        root.attributes('-topmost', bool(self.cfg['pin']))
        root.configure(bg='black')
        root.geometry('2x2+0+0')
        self.canvas_label = None
        self.layer = None
        if sys.platform == 'win32' and not headless:
            self.layer = gw.LayeredWindow(root)
        self._place_first()
        self.bind_events()
        self.character = None
        self.sync_character()
        self.log.event('app_start', t=clock(), log=str(self.log.path.name))
        self.brain.opening(exists)
        self.tick()

    def micro_busy(self):
        return bool(self.brain.kind or self.brain.phase!='idle')

    def micro_rect(self):
        px,py,ps=self.pet_box or ui.pet_rect(self.scale)
        return self.x+px,self.y+py,ps,ps

    def micro_cancel(self, event=None):
        if not self.micro.enabled:return
        if self.micro.capture=='panel':self.micro.cancel()
        try:self.root.grab_release()
        except tk.TclError:pass
        self.drag={}

    def micro_double(self,event):
        if self.micro.enabled and self.in_pet(event.x,event.y):self.micro.double(self.micro_busy())

    def sync_character(self):
        if self.cfg.get('free',True) and self.character is None:
            from free_character import FreeCharacter
            self.character=FreeCharacter(self)
        elif not self.cfg.get('free',True) and self.character is not None:
            self.character.close();self.character=None
        if self.character:self.character.root.attributes('-topmost',bool(self.cfg['pin']))

    def show_panel(self):
        self.root.deiconify();self.root.lift();self.sig=None
        self.redraw(force=True)

    # ───── 位置 ─────
    def _place_first(self):
        w, h = ui.canvas_size(self.brain.compact, self.scale)
        if self.cfg['x'] is not None:
            x, y = self.cfg['x'], self.cfg['y']
        else:
            left, top, right, bottom = gw.primary_work_area()
            x, y = right - w - 12, bottom - h - 8
        self.x, self.y = self.clamp(x, y, w, h)
        self.root.geometry(f'{w}x{h}+{self.x}+{self.y}')

    def clamp(self, x, y, w, h):
        """保证窗口至少有一块可抓取区域留在可见屏幕内，换显示器后也不会丢到屏幕外。"""
        left, top, right, bottom = gw.virtual_screen()
        keep = int(80 * self.scale)
        x = min(max(x, left - w + keep), right - keep)
        y = min(max(y, top), bottom - keep)
        return int(x), int(y)

    def move_to(self, x, y):
        w, h = self.size
        self.x, self.y = self.clamp(x, y, w, h)
        self.root.geometry(f'+{self.x}+{self.y}')
        self.sig = None

    size = (0, 0)

    def keep_on_screen(self, new_size):
        """窗口因内容变高时，如果底边会压到任务栏，就整体上移，不让按钮被挡住。"""
        left, top, right, bottom = gw.primary_work_area() if self.layer is None else self.layer.work_area()
        w, h = new_size
        if self.y + h > bottom and self.y < bottom:
            self.y = max(top, bottom - h - int(4 * self.scale))
            self.root.geometry(f'+{self.x}+{self.y}')

    # ───── 输入 ─────
    def bind_events(self):
        r = self.root
        r.bind('<Motion>', self.on_motion)
        r.bind('<Leave>', self.on_leave)
        r.bind('<FocusOut>',self.micro_cancel)
        r.bind('<Unmap>',self.micro_cancel)
        r.bind('<Double-Button-1>',self.micro_double)
        r.bind('<ButtonPress-1>', self.on_down)
        r.bind('<B1-Motion>', self.on_drag)
        r.bind('<ButtonRelease-1>', self.on_up)
        r.bind('<Button-3>', self.popup)
        for key, ident in (('c', 'cal_straight'), ('d', 'cal_down'), ('r', 'ask'), ('space', 'timer')):
            r.bind(f'<KeyPress-{key}>', lambda e, i=ident: self.activate(i))
            if len(key) == 1:
                r.bind(f'<KeyPress-{key.upper()}>', lambda e, i=ident: self.activate(i))
        r.bind('<Escape>', lambda e: self.close())
        r.protocol('WM_DELETE_WINDOW', self.close)
        r.focus_force()

    def which(self, x, y):
        ident, enabled, tip = ui.hit_test(self.hits, x, y)
        return ident, enabled, tip

    def in_pet(self, x, y):
        if self.character is not None:return False
        px, py, ps = self.pet_box or ui.pet_rect(self.scale)
        return px <= x < px + ps and py <= y < py + ps

    def pet_hit(self, x, y):
        """命中角色：head（上 40%）、body 或 outside，局部坐标按角色框归一化。"""
        px, py, ps = self.pet_box or ui.pet_rect(self.scale)
        lx, ly = (x - px) / ps, (y - py) / ps
        inside = 0 <= lx <= 1 and 0 <= ly <= 1
        return ('head' if ly < .4 else 'body') if inside else 'outside', [lx, ly]

    def set_hot(self, ident, tip=''):
        if ident != self.hot or tip != self.tip:
            self.hot, self.tip = ident, tip
            self.sig = None
        self.root.configure(cursor='hand2' if ident else 'arrow')

    def on_leave(self,e):
        self.set_hot(None)
        self.micro.hover((e.x_root,e.y_root),False,self.micro_busy())

    def on_motion(self, e):
        self.micro.hover((e.x_root,e.y_root),self.in_pet(e.x,e.y),self.micro_busy())
        ident, enabled, tip = self.which(e.x, e.y)
        self.set_hot(ident if enabled else None, tip)

    def on_down(self, e):
        self.root.focus_force()
        ident, enabled, _ = self.which(e.x, e.y)
        self.press = (e.x, e.y)
        self.drag = dict(x=e.x_root, y=e.y_root, wx=self.x, wy=self.y, moved=False, id=None, pet=False)
        if ident and enabled:
            self.down = ident
            self.sig = None
            return
        if self.in_pet(e.x, e.y):
            self.drag['pet'] = True
            self.pet_pointer('down', e)
            if self.micro.enabled:
                try:self.root.grab_set()
                except tk.TclError:self.micro_cancel()

    def gesture_mode(self):
        """感知开着时，在角色上的短拖动按摸头/转圈手势转发给后端；否则一律是移动窗口。"""
        b = self.brain
        return bool(b.online and b.sensor)

    def on_drag(self, e):
        d = self.drag
        if not d:
            return
        dx, dy = e.x_root - d['x'], e.y_root - d['y']
        if d.get('pet'):self.micro.dragging(dx,self.micro_busy())
        if abs(dx) + abs(dy) > 5 * self.scale:
            d['moved'] = True
        if self.down:
            return
        if d['pet'] and self.gesture_mode():
            # 手势：窗口保持不动，原始坐标交给后端判断。拖得很远说明想搬窗口，放弃手势。
            if abs(dx) + abs(dy) > 160 * self.scale:
                self.pet_pointer('cancel', e)
                d['pet'] = False
                d['wx'], d['wy'] = self.x, self.y
                d['x'], d['y'] = e.x_root, e.y_root
                return
            self.pet_pointer('move', e)
        elif d['moved']:
            self.move_to(d['wx'] + dx, d['wy'] + dy)

    def on_up(self, e):
        micro_drag=self.micro.track
        d, was = self.drag, self.down
        self.down = None
        self.sig = None
        if was:
            ident, enabled, _ = self.which(e.x, e.y)
            if ident == was and enabled and not d.get('moved'):
                self.activate(was)
        elif d.get('pet') and (d.get('id') or self.micro.track):
            self.pet_pointer('up', e)
        if self.micro.enabled and d.get('pet'):
            self.micro.release(micro_drag,(e.x_root,e.y_root),self.micro_busy())
            try:self.root.grab_release()
            except tk.TclError:pass
        if d.get('moved') and not was:
            self.cfg['x'], self.cfg['y'] = self.x, self.y
            pet_settings.save(self.cfg, self.settings_path)
        self.drag = {}

    def pet_pointer(self, action, e):
        """把角色上的原始指针转给后端（协议见 FISH_BACKEND.md）。识别摸头和转圈的是后端，这里只转发。"""
        d = self.drag
        if self.micro.enabled:
            self.micro.record(action,(e.x_root,e.y_root),self.micro_rect(),'panel',self.gesture_mode())
            if action=='down':d['id']='micro'
            if action in ('up','cancel'):d['id']=None
            return
        if not self.gesture_mode():
            return
        if action == 'down':
            d['id'] = f'd{int(self.clock() * 1000)}'
        drag_id = d.get('id')
        if not drag_id:
            return
        if action == 'cancel':
            rec = dict(action='cancel', drag_id=drag_id)
            d['id'] = None                       # 取消后同一次拖动不再发 move 或 up
        else:
            hit, local = self.pet_hit(e.x, e.y)
            rec = dict(action=action, drag_id=drag_id, hit=hit, local=local, screen=[e.x_root, e.y_root])
            if action == 'down':
                px, py, ps = self.pet_box or ui.pet_rect(self.scale)
                rec.update(center=[self.x + px + ps / 2, self.y + py + ps / 2], size=[ps, ps])
            if action == 'up':
                d['id'] = None
        try:
            self.link.pointer(**rec)
        except Exception:
            pass

    # ───── 动作 ─────
    def activate(self, ident):
        b = self.brain
        if ident == 'companion':
            self.do_companion()
            return
        self.feedback_at = self.clock()
        act = b.action(ident)
        if act is None:
            return
        if act[0] == 'cmd':
            self.command(act[1], act[2])
        else:
            getattr(self, 'do_' + act[1])()

    NEEDS_CAMERA = ('ask', 'invite_cup', 'calibrate')

    def command(self, name, value=None):
        b = self.brain
        if name in self.NEEDS_CAMERA and not (b.online and b.sensor):
            b.say('这个功能需要摄像头：先打开右上角「感知」。感知默认关闭，不会自动开摄像头。', 'warn', 6)
            self.sig = None
            return
        if name == 'calibrate' and b.activity in brain_mod.FRAMING:
            b.say(brain_mod.FRAMING[b.activity], 'warn', 8)     # 仍然发命令，提示只是让用户知道现在多半会失败
        if not b.online:
            # 计时器不需要摄像头：没开感知时也拉起后端，但不启动摄像头
            if not self.boot(sense=False):
                return
        ok = False
        try:
            ok = self.link.send(name, value) is not False
            if not ok:
                b.say('命令没发出去：后端已断开或队列繁忙。', 'warn', 6)
        except Exception as exc:
            b.say(f'命令未发出：{exc}', 'warn', 6)
        self.log.event('ui_command', t=self.clock(), name=name,
                       value='' if value is None else str(value), reason='sent' if ok else 'not_sent')
        self.sig = None

    def boot(self, sense=True):
        """启动后端子进程。sense=False 时只跑计时器，不碰摄像头。"""
        b = self.brain
        try:
            if self.link.start() is False:
                raise RuntimeError('无法启动 Python 后端')
        except Exception as exc:
            b.say(f'启动失败：{exc}', 'warn', 10)
            return False
        b.online, b.sensor, b.starting = True, sense, sense
        if sense:
            b.stage_note = '正在启动感知……'
            b.say('正在启动摄像头。第一次要加载视觉模型，请稍等。', 'info', 0)
        self.log.event('ui_sensing', t=self.clock(), enabled=sense, reason='boot')
        return True

    def do_sense(self):
        b = self.brain
        if not b.online:
            self.boot(sense=True)
        else:
            self.command('pause_sensing' if b.sensor else 'resume_sensing')
            self.log.event('ui_sensing', t=self.clock(), enabled=not b.sensor, reason='toggle')
        self.sig = None

    def do_gaze(self):
        overlay = getattr(self, 'gaze_overlay', None)
        if overlay and not overlay.closed:
            overlay.close()
            return
        if not (self.brain.online and self.brain.sensor):
            self.brain.say('请先打开感知，再开启实验视线追踪。', 'warn', 6)
            self.sig = None
            return
        from fish_gaze import GazeOverlay
        self.gaze_overlay = GazeOverlay(self.root, self.clock, gw.primary_work_area(),
            lambda text: self.brain.say(text, 'warn', 10))

    def do_close(self):
        self.close()

    def _panel(self, name):
        self.brain.open_panel(name)
        self.hot, self.sig = None, None

    def do_panel_main(self):
        self._panel('main')

    def do_panel_stats(self):
        self._panel('stats')

    def do_panel_settings(self):
        self._panel('settings')

    def do_set_micro_options(self):
        self.brain.open_panel('micro');self.sig=None;self.redraw(force=True)

    def _setting(self, ident):
        if self.brain.change_setting(ident):
            if ident == 'set_skin':
                import skin_manager
                self.skin_data, warning = skin_manager.load(self.brain.cfg['skin'])
                self.brain.cfg['skin'] = self.skin_data['name']
                if warning and not self.skin_warned:
                    self.brain.say(warning, 'warn', 10)
                    self.skin_warned = True
                skin_manager.save(self.skin_data['name'], self.skin_path)
            self.cfg = dict(self.brain.cfg, x=self.cfg['x'], y=self.cfg['y'], compact=self.brain.compact)
            self.refresh_theme(force=True)
            self.root.attributes('-topmost', bool(self.cfg['pin']))
            self.sync_character()
            if self.micro.enabled and not self.cfg.get('micro',True):
                self.micro_cancel()
                if self.character:self.character.cancel()
            self.micro.configure(self.cfg)
            pet_settings.save(self.cfg, self.settings_path)
            self.sig = None

    def __getattr__(self, name):
        # do_set_water 等设置行动作统一走 _setting，避免为每一行写一个方法
        if name.startswith('do_set_'):
            return lambda: self._setting(name[3:])
        raise AttributeError(name)

    def do_fold(self):
        self.brain.compact = self.cfg['compact'] = not self.brain.compact
        pet_settings.save(self.cfg, self.settings_path)
        self.sig = None

    def do_pin(self):
        b = self.brain
        b.pin = self.cfg['pin'] = not b.pin
        self.root.attributes('-topmost', b.pin)
        if self.character:self.character.root.attributes('-topmost',b.pin)
        pet_settings.save(self.cfg, self.settings_path)
        self.sig = None

    def do_log(self):
        try:
            os.startfile(self.log.dir)
        except (OSError, AttributeError):
            self.brain.say(f'日志目录：{self.log.dir}', 'info', 10)

    def do_credit(self):
        from tkinter import messagebox
        messagebox.showinfo('素材与来源', CREDITS, parent=self.root)

    def popup(self, event):
        b = self.brain
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label='隐藏控制面板（双击角色找回）', command=self.root.withdraw) if self.character else None
        menu.add_command(label='回到界面里' if self.character else '角色自由活动', command=lambda:self._setting('set_free'))
        menu.add_command(label='展开面板' if b.compact else '收起为小条', command=self.do_fold)
        menu.add_command(label='取消置顶' if b.pin else '保持置顶', command=self.do_pin)
        menu.add_command(label='关闭微交互' if self.micro.enabled else '开启微交互',command=lambda:self._setting('set_micro'))
        menu.add_separator()
        menu.add_command(label='实验：视线追踪（开关 / 重新校准）', command=self.do_gaze)
        menu.add_command(label='离线试动作', command=self.offline)
        menu.add_command(label='打开记录目录', command=self.do_log)
        menu.add_command(label='素材与来源', command=self.do_credit)
        menu.add_separator()
        menu.add_command(label='退出', command=self.close)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def offline(self):
        b = self.brain
        if b.online and b.sensor:
            b.say('感知开启中，先暂停感知再试动作。', 'warn', 5)
        else:
            b.transient, b.until = b.pick_idle(exists), self.clock() + 2.5
            b.say('手动预览动作，不是摄像头识别结果。', 'info', 4)
            self.log.event('ui_preview', t=self.clock(), activity='preview', reason='not_recognition')
        self.sig = None
    # ───── 重绘 ─────
    def set_clip(self, path):
        if path == self.clip:
            return
        try:
            frames, times = load_frames(path)
        except Exception:
            path = brain_mod.BASE_IDLE
            frames, times = load_frames(path)
        self.clip, self.frames, self.times = path, frames, times
        self.index, self.next_frame = 0, 0.0
        self.sig = None

    def current_frame(self, now):
        if now >= self.next_frame:
            self.index = (self.index + 1) % len(self.frames) if self.next_frame else 0
            self.next_frame = now + self.times[self.index] / 1000 / self.micro.frame(self.micro_busy())['speed']
            self.sig = None
        return self.frames[self.index]

    def compose(self, view, now):
        """界面层只在内容变化时重画并缓存；动画帧每次只做缩放与合成。"""
        pulse = int(now * 4) % 4 / 4                   # 状态点呼吸：一秒四档，避免每帧重画
        ui_key = (view.status_text, view.status_kind, view.switch_on, view.phase_text, view.time_text,
                  view.sub_text, round(view.ring or 0, 3), view.message, view.message_kind,
                  view.countdown and (view.countdown[1], round(view.countdown[0], 2)),
                  tuple(repr(r) for r in view.rows), view.footer, view.tip, view.compact,
                  view.pill_text, repr(view.pill_btn), tuple(view.links), self.hot, self.down, pulse)
        ui_key += (self.dark, self.cfg.get("skin", "classic"))
        if ui_key != self.ui_key:
            self.ui_key = ui_key
            self.ui_img, self.hits, self.pet_box = ui.render(view, self.scale, hot=self.hot,
                                                               down=self.down, pulse=pulse, dark=self.dark, skin=self.skin_data)
        px, py, ps = self.pet_box
        img = self.ui_img.copy()
        frame = self.current_frame(now).resize((ps, ps), Image.Resampling.LANCZOS)
        mf=self.micro.frame(self.micro_busy())
        if mf['clip']=='walk_left':
            from PIL import ImageOps
            frame=ImageOps.mirror(frame)
        if mf['sy']!=1:frame=frame.resize((ps,int(ps*mf['sy'])),Image.Resampling.LANCZOS)
        # 点击后的弹跳与呼吸浮动仅作用于角色，不移动按钮命中区域。
        age = now - self.feedback_at
        bounce = -int(9 * self.scale * math.sin(math.pi * age / .45)) if 0 <= age < .45 else 0
        if self.character is None:
            img.alpha_composite(frame, (px+int(mf['offset'][0]), py+bounce+int(mf['offset'][1])))
        else:
            ui.draw_text(img,(px+ps/2,py+ps/2),'角色在桌面活动',ui.font('ui',12*self.scale),ui.P.secondary,'mm')
        return img

    ui_key = ui_img = pet_box = None

    def present(self, img):
        if self.size != (0, 0) and img.height > self.size[1]:
            self.keep_on_screen(img.size)
        self.size = img.size
        if self.layer is not None:
            self.layer.present(img, self.x, self.y)
        self.last_image = img
        w, h = img.size
        if self.root.winfo_width() != w or self.root.winfo_height() != h:
            self.root.geometry(f'{w}x{h}+{self.x}+{self.y}')

    def redraw(self, force=False):
        now = self.clock()
        b = self.brain
        roaming = self.character is not None and now < self.character.walk_until and not b.paused and not self.character.drag
        base='greeting/002-walk.gif' if roaming and b.logical_state(now)=='idle' else b.choose_clip(exists)
        mf=self.micro.frame(self.micro_busy())
        clip=mf['clip']
        if clip:
            key='peek' if clip=='peek' else ('cheer' if clip=='cheer' else ('wait' if clip=='wait' else 'dizzy'))
            choices=b.POOLS[key] if hasattr(b,'POOLS') else brain_mod.POOLS[key]
            base='greeting/002-walk.gif' if clip.startswith('walk_') else next((p for p in choices if exists(p)),base)
        self.set_clip(base)
        view = b.view(tip=self.tip)
        if mf['line']:view.message=mf['line'];view.message_kind='info'
        growth = self.companion_state['growth']
        view.footer = f"{growth['level_name']} · 亲密 {growth['intimacy']:.0f} · 饱食 {growth['satiety']:.0f}"
        view.links = list(view.links) + [('companion', 'chat', '陪伴状态与回忆')]
        before = (self.index, self.clip)
        self.current_frame(now)                      # 推进动画；帧号变了才需要重画
        key = (view.status_kind, self.hot, self.down, self.index, self.clip, self.size,
               int(now * 30) if now-self.feedback_at < .5 or (self.micro.enabled and (self.micro.impulse or now<self.micro.until or now<self.micro.edge_until)) else 0,
               int(now * 4) if view.status_kind in ('live', 'wait') or self.cfg.get('skin') == 'aquarium' else 0,
               view.time_text, view.message, view.tip, view.compact, tuple(repr(r) for r in view.rows),
               view.countdown and view.countdown[1], view.status_text, view.switch_on)
        if not force and key == self.sig and before == (self.index, self.clip):
            return
        self.sig = key
        self.present(self.compose(view, now))

    def tick(self):
        if self.closed:
            return
        try:
            self.poll_once()
        finally:
            if not self.closed:
                self.job = self.root.after(ANIM_MS, self.tick)

    def refresh_theme(self, force=False):
        """主题为「跟随系统」时，每两秒读一次系统外观；切换后整张图重画。"""
        now = self.clock() if hasattr(self, 'clock') else 0.0
        if not force and now - self.dark_checked < 2.0:
            return
        self.dark_checked = now
        theme = self.cfg.get('theme', 'auto')
        dark = gw.system_dark() if theme == 'auto' else theme == 'dark'
        if dark != self.dark or force:
            self.dark = dark
            self.sig = None

    def poll_once(self):
        b = self.brain
        now = self.clock()
        overlay = getattr(self, 'gaze_overlay', None)
        if overlay: overlay.tick(b.online and b.sensor)
        self.refresh_theme()
        if self.micro.hover_at is not None:self.micro.hover(self.micro.hover_pos,True,self.micro_busy())
        if self.micro.track and self.micro.track['sent'] and not (b.online and b.sensor):self.micro.cancel()
        if self.micro.track and self.micro.capture=='panel' and self.root.grab_current()!=self.root:self.micro_cancel()
        if now - self.companion_tick >= 1:
            self.companion_tick = now
            tick_events=self.companion.persona.tick(time())
            for event in tick_events:self.micro.event(event,self.micro_busy())
            self.companion_state = self.companion.snapshot()
        until, dx, dy = getattr(self, '_wave_run', (0, 0, 0))
        last = getattr(self, '_wave_last', now)
        self._wave_last = now
        if self.character is None and now < until and b.online and not b.paused and not self.drag:
            dt = min(.08, max(0, now-last))
            self.move_to(self.x + dx*360*dt, self.y + dy*360*dt)
        if b.online:
            for e in self.link.poll():
                self.handle(e)
            self.drain_stage()
        b.maybe_idle_act(exists)
        if b.remind(now):
            self.log.event('reminder', t=now, reason='nudge')
        self.focus.update(b.phase, b.paused, b.session, now)
        self.redraw()
        if self.character:
            self.character.tick(now,self.current_frame(now))

    def handle(self, e):
        """先记录原始事件，再交给界面处理，保证日志与屏幕看到的一致。"""
        p = e.get('payload') or {}
        self.micro.event(e,self.micro_busy())
        if e.get('event') == 'gaze_sample':
            overlay = getattr(self, 'gaze_overlay', None)
            if overlay: overlay.feed(p.get('point'))
            return  # Do not persist high-frequency gaze samples in logs.

        if e.get('event') == 'hand_wave':
            direction = p.get('direction')
            vector = {'left':(-1,0),'right':(1,0),'up':(0,-1),'down':(0,1)}.get(direction)
            if vector:
                self._wave_run = (self.clock()+.8, *vector)
                if self.character:self.character.wave(*vector,self.clock())
                self.brain.transient = 'greeting/002-walk.gif'
                self.brain.until = self.clock()+.8

        self.log.event('backend:' + str(e.get('event')), t=e.get('t'), iid=e.get('interaction_id'),
                       sid=e.get('session_id'), **p)
        self.brain.on_event(e, send=self.command, exists=exists)
        name = e.get('event')
        if self.cognition:
            method = {'activity_changed': 'on_activity', 'ask_rest': 'on_ask',
                      'rest_started': 'on_rest', 'ask_corrected': 'on_corrected',
                      'ask_expired': 'on_expired'}.get(name)
            if method:
                getattr(self.cognition, method)(p.get('activity') if name == 'activity_changed' else e.get('interaction_id'))
        for response in self.companion.feed(e, time()):
            self.micro.event(response,self.micro_busy())
            payload = response.get('payload') or {}
            self.log.event(response['event'], t=self.clock(), **payload)
            if response['event'] == 'persona_line':
                self.brain.say(payload['text'], 'ok', 7)
        self.companion_state = self.companion.snapshot()
        if name in ('pet_stroked', 'pet_spun', 'growth_changed', 'rest_started', 'ask_corrected'):
            self.feedback_at = self.clock()
        self.sig = None

    def drain_stage(self):
        """摄像头子进程加载时在 stderr 打印 1/4 到 4/4，转成状态栏进度。"""
        b = self.brain
        if not b.starting or b.stream_ok:
            return
        lines = getattr(self.link, 'diagnostics', ())
        for line in reversed(lines):
            m = brain_mod.STAGE_RE.search(line)
            if m:
                note = f'启动摄像头 {m.group(1)}/4'
                if note != b.stage_note:
                    b.stage_note = note
                    self.sig = None
                break

    def do_companion(self):
        from tkinter import messagebox
        state = self.companion.snapshot()
        g, m = state['growth'], state['mood']
        lines = [f"关系：{g['level_name']}  亲密：{g['intimacy']:.0f}  饱食：{g['satiety']:.0f}",
                 f"活跃：{m['arousal']:.0%}  精力：{m['energy']:.0%}"]
        for e in self.companion.startup_events() + self.companion.report():
            payload = e.get('payload', {})
            lines.extend(payload.get('lines', []))
            if payload.get('text'): lines.append(payload['text'])
        if self.cognition:
            lines.append(self.cognition.line(self.brain.sensor, self.brain.calibrated['straight']))
        messagebox.showinfo('陪伴与成长', '\n\n'.join(lines), parent=self.root)

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.micro.cancel()
        if self.character:self.character.close()
        wall = time()
        self.companion.persona.last_save = -1e9
        self.companion.growth.last_save = -1e9
        self.companion.persona._save(wall)
        self.companion.growth._save(wall)
        if self.cognition:
            self.cognition.consolidate()
        now = self.clock()
        self.focus.close(now)
        self.log.event('app_close', t=now, seconds=round(self.focus.log.focus_total, 1))
        if self.job:
            self.root.after_cancel(self.job)
        try:
            self.link.close()
        finally:
            if self.layer is not None:
                self.layer.close()
            self.root.destroy()


class FakeLink:
    """无摄像头、无子进程的假后端，供冒烟测试和界面预览使用。"""

    def __init__(self):
        self.started = self.closed = False
        self.sent, self.events, self.pointers = [], [], []
        self.diagnostics = ()

    def start(self):
        self.started = True

    def send(self, name, value=None):
        self.sent.append((name, value))

    def pointer(self, **fields):
        self.pointers.append(fields)

    def poll(self):
        ev, self.events = self.events, []
        return ev

    def close(self):
        self.closed = True


def smoke(root):
    """无摄像头的端到端冒烟：分层窗口、随机动作池、校准引导、询问、休息、碰杯、专注计时与日志。"""
    import json
    from pathlib import Path
    POOLS, IDLE_POOL = brain_mod.POOLS, brain_mod.IDLE_POOL
    link, now = FakeLink(), [0.]
    tmp = tempfile.mkdtemp(prefix='fish-pet-log-')
    ui_ = Pet(root, link, lambda: now[0], random.Random(7), log_dir=tmp, settings_path='')
    b = ui_.brain
    root.update_idletasks()

    def ev(n, p=None, i=None, sid=None):
        link.events.append(dict(event=n, t=now[0], payload=p or {}, interaction_id=i, session_id=sid))
        ui_.poll_once()
    try:
        assert not link.started and int(root.overrideredirect()) == 1
        assert ui_.clip in IDLE_POOL or ui_.clip in POOLS['read']
        assert ui_.cfg['pin'] is True and not b.online
        ui_.activate('start')                              # 没开感知也能用计时器，且不启动摄像头
        assert link.started and b.online and not b.sensor
        ev('ready'); assert ('get_state', None) in link.sent
        ev('state', dict(sensing=False, phase='idle', remaining=0))
        ui_.activate('ask'); assert 'ask' not in [n for n, _ in link.sent]
        ev('focus_started', dict(deadline=1500), sid='s1'); now[0] = 300
        ev('state', dict(sensing=False, phase='focusing', remaining=1200, session_id='s1'))
        assert b.view().time_text == '20:00' and b.view().phase_text == '专注中'
        ui_.activate('sense'); assert link.sent[-1][0] == 'resume_sensing'
        ev('sensing_changed', dict(enabled=True)); ev('camera_status', dict(stage='streaming'))
        assert not b.calibrated['straight'] and '平视' in b.view().message
        ui_.activate('ask'); ev('error', dict(code='unavailable', message='x'))
        ui_.activate('cal_straight'); ui_.activate('cal_down')
        assert link.sent[-2:] == [('calibrate', 'straight'), ('calibrate', 'down')]
        ev('camera_status', dict(stage='calibrated_straight')); ev('camera_status', dict(stage='calibrated_down'))
        ev('activity_changed', dict(activity='疑似读书')); assert ui_.clip in POOLS['read']
        now[0] = 310; ev('ask_rest', dict(deadline=315), 'i1'); assert ui_.clip in POOLS['ask']
        ui_.activate('confirm'); assert link.sent[-1] == ('confirm_rest', 'i1')
        ev('ask_expired', {}, 'old'); assert ui_.clip in POOLS['ask']
        ev('ask_expired', {}, 'i1'); assert ui_.clip in POOLS['read']
        ev('rest_started', dict(deadline=330), 'i2'); assert ui_.clip in POOLS['rest']
        ev('rest_finished', {}, 'i2'); ev('cup_invited', dict(deadline=345), 'i3'); assert ui_.clip in POOLS['cup']
        ev('cup_cheers', {}, 'i3'); assert ui_.clip in POOLS['cheer']
        ui_.activate('sense'); assert link.sent[-1][0] == 'pause_sensing'
        ui_.activate('fold'); assert b.compact; ui_.activate('fold'); assert not b.compact
        ev('timer_paused', dict(phase='focusing', remaining=900)); assert abs(ui_.focus.today(now[0]) - 310) < 400
        assert ui_.hits and all(len(h[1]) == 4 for h in ui_.hits)
        logfile = next(Path(tmp).glob('*.jsonl'))
        records = [json.loads(line) for line in logfile.read_text(encoding='utf-8').splitlines()]
        assert any(r['event'] == 'focus_segment' for r in records)
        assert any(str(r['event']).startswith('backend:ask_rest') for r in records)
        assert not any(k in r for r in records for k in ('image', 'landmarks', 'frame'))
    finally:
        ui_.close()
    assert link.closed
    print('PASS: glass pet + fake link; timer without camera, guided calibration, ask/rest/cup flows, '
          'random pools, fold, focus log, shutdown. No camera used.')


def write_backend_config(settings_path=None):
    """把当前时长预设写成后端 --config 文件，放在系统临时目录。默认预设时返回 None，沿用后端默认值。"""
    import json
    cfg = pet_settings.load(settings_path or pet_settings.PATH)
    if cfg['preset'] == pet_settings.DEFAULTS['preset']:
        return None
    path = os.path.join(tempfile.gettempdir(), 'fish-pet-backend.json')
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(pet_settings.backend_config(cfg), fh)
    return path


def snapshot(root, name, delay=0.35):
    """截取桌面上桌宠窗口所在区域，只用于本机视觉验收；不含摄像头画面。"""
    import time
    from PIL import ImageGrab
    end = time.time() + delay
    while time.time() < end:
        root.update()
        time.sleep(.01)
    return ImageGrab.grab()


def preview(root):
    """用假后端把几个典型状态依次显示出来并截图，保存到 logs/。"""
    import time
    link, now = FakeLink(), [0.]
    tmp = tempfile.mkdtemp(prefix='fish-pet-prev-')
    ui_ = Pet(root, link, lambda: now[0], random.Random(3), log_dir=tmp, settings_path='')
    root.update()
    shots = []

    def ev(n, p=None, i=None, sid=None):
        link.events.append(dict(event=n, t=now[0], payload=p or {}, interaction_id=i, session_id=sid))
        ui_.poll_once()

    def grab(tag):
        img = snapshot(root, tag)
        x, y, (w, h) = ui_.x, ui_.y, ui_.size
        out = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logs', f'_ui_{tag}.png')
        img.crop((max(0, x - 20), max(0, y - 20), x + w + 20, y + h + 20)).save(out)
        shots.append(out)
    try:
        ui_.boot(sense=True)
        ev('ready')
        ev('state', dict(sensing=True, phase='idle', remaining=0))
        ev('camera_status', dict(stage='streaming'))
        grab('1_calibrate')
        ev('camera_status', dict(stage='calibrated_straight'))
        ev('camera_status', dict(stage='calibrated_down'))
        now[0] = 1
        ev('focus_started', dict(deadline=1501), sid='s1')
        now[0] = 301
        ev('activity_changed', dict(activity='疑似读书'))
        grab('2_focus')
        ev('ask_rest', dict(deadline=306), 'i1')
        now[0] = 303
        grab('3_ask')
        ui_.brain.compact = True
        grab('4_compact')
    finally:
        ui_.close()
    for path in shots:
        print(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', default='0')
    parser.add_argument('--debug', action='store_true')
    parser.add_argument('--smoke-test', action='store_true')
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--skin')
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--micro',dest='micro',action='store_true',default=None)
    group.add_argument('--no-micro',dest='micro',action='store_false')
    args = parser.parse_args()
    global SKIN_OVERRIDE, MICRO_OVERRIDE
    SKIN_OVERRIDE = args.skin
    MICRO_OVERRIDE=args.micro
    if not args.smoke_test and not args.preview and args.skin:
        import skin_manager
        from fish_runtime import user_dir
        data, _ = skin_manager.load(args.skin)
        skin_manager.save(data['name'], user_dir() / 'skin_state.json')
    root = tk.Tk()
    if args.smoke_test:
        smoke(root)
        return
    if args.preview:
        preview(root)
        return
    from pet_link import Link
    cfg_path = write_backend_config()
    Pet(root, Link(source=args.source, debug=args.debug, config=cfg_path))
    root.mainloop()


if __name__ == '__main__':
    main()
