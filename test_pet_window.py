"""窗口层测试：真实 Tk 窗口 + 假后端，不使用摄像头。覆盖点击、键盘、拖动、手势转发和设置持久化。"""
import json
import math
import os
import random
import subprocess
import sys
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.argv = sys.argv[:1]
import 摄像头桌宠 as app     # noqa: E402
import glass_ui as ui        # noqa: E402
import pet_settings          # noqa: E402


class E:
    """与 Tk 事件同形的轻量事件：局部坐标加屏幕坐标。"""

    def __init__(self, pet, x, y):
        self.x, self.y, self.x_root, self.y_root = x, y, pet.x + x, pet.y + y


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()

    def setUp(self):
        self.link = app.FakeLink()
        self.tmp = tempfile.mkdtemp()
        self.settings = os.path.join(self.tmp, 's.json')
        # These tests exercise the legacy in-panel pointer gestures explicitly.
        pet_settings.save(dict(pet_settings.DEFAULTS, free=False), self.settings)
        self.pet = app.Pet(self.root, self.link, time.monotonic, random.Random(2),
                           log_dir=self.tmp, settings_path=self.settings)
        self.pump(8)

    def tearDown(self):
        if not self.pet.closed:
            self.pet.close()
        # close 会销毁窗口，下一例需要新的根窗口
        type(self).root = tk.Tk()

    def pump(self, n=4):
        for _ in range(n):
            self.pet.root.update()
            time.sleep(.02)

    def press(self, ident):
        for i, (x0, y0, x1, y1), enabled, _ in self.pet.hits:
            if i == ident:
                x, y = (x0 + x1) // 2, (y0 + y1) // 2
                self.pet.on_motion(E(self.pet, x, y))
                self.pet.on_down(E(self.pet, x, y))
                self.pet.on_up(E(self.pet, x, y))
                self.pump(2)
                return enabled
        self.fail(f'没有找到按钮 {ident}')

    def feed(self, *events):
        for n, p, i, sid in events:
            self.link.events.append(dict(event=n, t=0, payload=p, interaction_id=i, session_id=sid))
        self.pump(3)

    # ───── 点击与键盘 ─────
    def test_starts_offline_and_never_opens_camera(self):
        self.assertFalse(self.link.started)
        self.assertFalse(self.pet.brain.online)

    def test_start_button_runs_timer_without_camera(self):
        self.press('start')
        self.assertTrue(self.link.started)
        self.assertEqual(self.link.sent[-1], ('start', None))
        self.assertFalse(self.pet.brain.sensor)

    def test_camera_features_are_blocked_without_sensing(self):
        self.press('start')
        self.pet.activate('ask')
        self.pet.activate('cal_straight')
        self.assertNotIn(('ask', None), self.link.sent)
        self.assertIn('需要摄像头', self.pet.brain.message)

    def test_space_toggles_timer(self):
        self.pet.activate('timer')
        self.assertEqual(self.link.sent[-1], ('start', None))
        self.feed(('focus_started', {'deadline': 1500}, None, 's1'))
        self.pet.activate('timer')
        self.assertEqual(self.link.sent[-1], ('pause', None))

    def test_fold_and_panels_roundtrip(self):
        self.press('fold')
        self.assertTrue(self.pet.brain.compact)
        self.press('fold')
        self.press('stats')
        self.assertEqual(self.pet.brain.panel, 'stats')
        self.assertEqual([h[0] for h in self.pet.hits], ['back'])
        self.press('back')
        self.press('settings')
        self.assertEqual(self.pet.brain.panel, 'settings')
        self.press('back')
        self.assertEqual(self.pet.brain.panel, 'main')

    def test_disabled_button_does_nothing(self):
        self.pet.boot(sense=True)
        self.feed(('camera_status', {'stage': 'streaming'}, None, None))
        sent = list(self.link.sent)
        self.assertFalse(self.press('cal_down'))
        self.assertEqual(self.link.sent, sent)

    # ───── 设置持久化 ─────
    def test_setting_changes_are_saved_and_reloaded(self):
        self.press('settings')
        self.press('set_eye')
        self.press('set_preset')
        saved = pet_settings.load(self.settings)
        self.assertFalse(saved['eye'])
        self.assertNotEqual(saved['preset'], pet_settings.DEFAULTS['preset'])

    def test_theme_setting_switches_palette_and_persists(self):
        self.press('settings')
        for expected in ('light', 'dark', 'auto'):
            self.press('set_theme')
            self.assertEqual(pet_settings.load(self.settings)['theme'], expected)
            want = {'light': False, 'dark': True, 'auto': app.gw.system_dark()}[expected]
            self.assertEqual(self.pet.dark, want)
        self.press('back')
        self.pet.cfg['theme'] = 'dark'
        self.pet.refresh_theme(force=True)
        self.pump(2)
        self.assertTrue(self.pet.dark)
        self.pet.cfg['theme'] = 'light'
        self.pet.refresh_theme(force=True)
        self.assertFalse(self.pet.dark)

    def test_growing_window_stays_above_taskbar(self):
        left, top, right, bottom = self.pet.layer.work_area() if self.pet.layer else app.gw.primary_work_area()
        self.press('fold')                                    # 先折叠，再把窗口放到工作区底边
        w, h = self.pet.size
        self.pet.move_to(self.pet.x, bottom - h - 2)
        self.pump(2)
        self.press('fold')                                    # 展开后更高，不能压到任务栏
        self.pump(3)
        self.assertLessEqual(self.pet.y + self.pet.size[1], bottom)

    def test_position_saved_after_drag_and_clamped_on_reload(self):
        w, h = self.pet.size
        x0, y0 = self.pet.x, self.pet.y
        spot = self.blank_spot()
        self.pet.on_down(E(self.pet, *spot))
        e = E(self.pet, *spot)
        e.x_root, e.y_root = x0 + spot[0] - 60, y0 + spot[1] - 40
        self.pet.on_drag(e)
        self.pet.on_up(e)
        self.assertEqual((self.pet.x, self.pet.y), (x0 - 60, y0 - 40))
        self.assertEqual(pet_settings.load(self.settings)['x'], x0 - 60)
        self.pet.move_to(-50000, 50000)
        left, top, right, bottom = app.gw.virtual_screen()
        self.assertLess(self.pet.x, right)
        self.assertLess(self.pet.y, bottom)
        self.assertGreater(self.pet.x + w, left)

    def blank_spot(self):
        w, h = self.pet.size
        for yy in range(int(h * .45), h - 20, 6):
            for xx in range(30, w - 30, 6):
                if ui.hit_test(self.pet.hits, xx, yy)[0] is None and not self.pet.in_pet(xx, yy):
                    return xx, yy
        self.fail('找不到空白处')

    # ───── 角色手势 ─────
    def gesture(self, points):
        self.link.pointers.clear()
        self.pet.on_down(E(self.pet, *points[0]))
        for p in points[1:]:
            self.pet.on_drag(E(self.pet, *p))
        self.pet.on_up(E(self.pet, *points[-1]))
        return list(self.link.pointers)

    def backend(self, recs, dt):
        lines = [json.dumps({**r, 'type': 'pointer', 't': round(i * dt, 3)}) for i, r in enumerate(recs)]
        out = subprocess.run([sys.executable, '-X', 'utf8', str(ROOT / '大肥鱼.py'), '--mode', 'replay',
                              '--replay', '-'], input='\n'.join(lines).encode(), capture_output=True, timeout=15)
        return [json.loads(line)['event'] for line in out.stdout.splitlines()]

    def test_stroke_and_spin_are_forwarded_and_recognized(self):
        self.pet.brain.online = self.pet.brain.sensor = True
        px, py, ps = ui.pet_rect(self.pet.scale)
        cx, hy = px + ps // 2, py + int(ps * .2)
        stroke = [(cx - 14, hy)] + [(cx + (14 if i % 2 == 0 else -14), hy) for i in range(1, 7)]
        recs = self.gesture(stroke)
        self.assertEqual(recs[0]['action'], 'down')
        self.assertEqual(recs[-1]['action'], 'up')
        self.assertTrue(all(r['drag_id'] == recs[0]['drag_id'] for r in recs))
        self.assertIn('pet_stroked', self.backend(recs, .16))
        cy, r0 = py + ps // 2, ps * .32
        circle = [(int(cx + r0 * math.cos(math.radians(a))), int(cy + r0 * math.sin(math.radians(a))))
                  for a in range(0, 560, 40)]
        self.assertIn('pet_spun', self.backend(self.gesture(circle), .07))

    def test_tap_and_offline_send_nothing_recognizable(self):
        self.pet.brain.online = self.pet.brain.sensor = True
        px, py, ps = ui.pet_rect(self.pet.scale)
        recs = self.gesture([(px + ps // 2, py + 20)])
        self.assertEqual(self.backend(recs, .16), ['ready'])
        self.pet.brain.sensor = False
        self.assertEqual(self.gesture([(px + 10, py + 20), (px + 40, py + 20)]), [])

    def test_long_drag_on_pet_cancels_gesture_and_moves_window(self):
        self.pet.brain.online = self.pet.brain.sensor = True
        px, py, ps = ui.pet_rect(self.pet.scale)
        x0, y0 = self.pet.x, self.pet.y
        start = (px + ps // 2, py + 20)
        recs = self.gesture([start, (start[0] + 80, start[1]), (start[0] + 400, start[1] + 50),
                             (start[0] + 420, start[1] + 60)])
        self.assertIn('cancel', [r['action'] for r in recs])
        self.assertNotIn('up', [r['action'] for r in recs])
        self.assertNotEqual((self.pet.x, self.pet.y), (x0, y0))

    # ───── 重绘节流 ─────
    def test_idle_redraw_is_throttled(self):
        self.pump(3)
        calls = []
        orig = self.pet.present
        self.pet.present = lambda img: (calls.append(1), orig(img))
        t0 = time.time()
        while time.time() - t0 < 1.0:
            self.pet.root.update()
            time.sleep(.01)
        self.assertLess(len(calls), 60, '静止时不应以每帧 30 次以上的速度重绘整张图')


if __name__ == '__main__':
    unittest.main()
