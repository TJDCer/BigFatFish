"""界面逻辑（Brain）的确定性测试：不开窗口、不需要摄像头，时间由测试控制。"""
import random
import unittest

import pet_brain as pb
import glass_ui as ui


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def make(online=True, sensing=True, calibrated=True):
    clock = Clock()
    b = pb.Brain(clock, random.Random(1), focus_seconds=1500)
    b.online, b.sensor = online, online and sensing
    b.stream_ok = b.sensor
    b.calibrated = {'straight': calibrated, 'down': calibrated}
    return b, clock


def ev(b, name, payload=None, iid=None, t=0, sid=None):
    b.on_event(dict(event=name, t=t, payload=payload or {}, interaction_id=iid, session_id=sid))


def ids(rows):
    return [x.id for r in rows if isinstance(r, list) for x in r]


class Formatting(unittest.TestCase):
    def test_clock_rounds_up(self):
        self.assertEqual(pb.fmt_clock(0), '00:00')
        self.assertEqual(pb.fmt_clock(0.2), '00:01')
        self.assertEqual(pb.fmt_clock(59.01), '01:00')
        self.assertEqual(pb.fmt_clock(1500), '25:00')
        self.assertEqual(pb.fmt_clock(3661), '1:01:01')

    def test_errors_are_translated(self):
        self.assertIn('占用', pb.friendly_error('无法打开摄像头，请检查连接、占用和权限。'))
        self.assertIn('已经在专注', pb.friendly_error('Cannot start another focus session now'))
        self.assertTrue(pb.friendly_error('未知问题').startswith('提示：'))
        self.assertTrue(pb.friendly_error('未知问题', fatal=True).startswith('出错了：'))


class Timer(unittest.TestCase):
    def test_countdown_uses_deadline_and_freezes_on_pause(self):
        b, c = make()
        ev(b, 'focus_started', {'deadline': 1500}, t=0, sid='s1')
        c.t = 300
        self.assertEqual(b.view().time_text, '20:00')
        self.assertAlmostEqual(b.view().ring, 0.2, places=2)
        ev(b, 'timer_paused', {'phase': 'focusing', 'remaining': 1190}, t=310)
        c.t = 900
        self.assertEqual(b.view().time_text, '19:50')
        self.assertEqual(b.view().ring_kind, 'paused')
        self.assertIn('已暂停', b.view().phase_text)

    def test_resume_recomputes_from_deadline(self):
        b, c = make()
        ev(b, 'focus_started', {'deadline': 1500}, t=0, sid='s1')
        ev(b, 'timer_paused', {'phase': 'focusing', 'remaining': 1000}, t=500)
        c.t = 800
        ev(b, 'timer_resumed', {'phase': 'focusing', 'deadline': 1800}, t=800)
        self.assertEqual(b.view().time_text, '16:40')
        c.t = 860
        self.assertEqual(b.view().time_text, '15:40')

    def test_idle_shows_full_length_and_no_ring(self):
        b, _ = make()
        v = b.view()
        self.assertEqual((v.phase_text, v.time_text, v.ring), ('待命', '25:00', 0))

    def test_break_has_own_total(self):
        b, c = make()
        ev(b, 'break_started', {'phase': 'short_break', 'deadline': 300}, t=0)
        c.t = 150
        v = b.view()
        self.assertEqual((v.phase_text, v.time_text, v.ring_kind), ('短休中', '02:30', 'break'))
        self.assertAlmostEqual(v.ring, 0.5, places=2)


class Buttons(unittest.TestCase):
    def test_idle_offers_start_and_calibration(self):
        b, _ = make(calibrated=False)
        got = ids(b.view().rows)
        self.assertIn('start', got)
        self.assertIn('cal_straight', got)
        self.assertNotIn('pause', got)

    def test_down_calibration_locked_until_straight_done(self):
        b, _ = make(calibrated=False)
        down = [x for r in b.view().rows if isinstance(r, list) for x in r if x.id == 'cal_down'][0]
        self.assertFalse(down.enabled)
        b.calibrated['straight'] = True
        down = [x for r in b.view().rows if isinstance(r, list) for x in r if x.id == 'cal_down'][0]
        self.assertTrue(down.enabled)

    def test_ask_and_cup_disabled_until_calibrated(self):
        b, _ = make(calibrated=False)
        for x in [x for r in b.view().rows if isinstance(r, list) for x in r if x.id in ('ask', 'cup')]:
            self.assertFalse(x.enabled)
            self.assertIn('校准', x.tip)

    def test_running_timer_buttons(self):
        b, _ = make()
        ev(b, 'focus_started', {'deadline': 1500}, sid='s1')
        self.assertEqual(ids(b.view().rows)[:3], ['pause', 'stop', 'skip'])
        ev(b, 'timer_paused', {'remaining': 100})
        self.assertEqual(ids(b.view().rows)[0], 'resume')

    def test_offline_timer_only_hides_camera_rows(self):
        b, _ = make(online=True, sensing=False)
        got = ids(b.view().rows)
        self.assertIn('start', got)
        self.assertFalse({'ask', 'cup', 'cal_straight'} & set(got))

    def test_confirm_only_while_asking(self):
        b, _ = make()
        self.assertIsNone(b.action('confirm'))
        ev(b, 'ask_rest', {'deadline': 5}, iid='i1')
        self.assertEqual(b.action('confirm'), ('cmd', 'confirm_rest', 'i1'))
        self.assertIn('confirm', ids(b.view().rows))

    def test_space_key_picks_by_phase(self):
        b, _ = make()
        self.assertEqual(b.action('timer'), ('cmd', 'start', None))
        ev(b, 'focus_started', {'deadline': 1500}, sid='s1')
        self.assertEqual(b.action('timer'), ('cmd', 'pause', None))
        ev(b, 'timer_paused', {'remaining': 5})
        self.assertEqual(b.action('timer'), ('cmd', 'resume', None))

    def test_unknown_id(self):
        b, _ = make()
        self.assertIsNone(b.action('nope'))


class Events(unittest.TestCase):
    def test_ask_countdown_and_expiry_by_id(self):
        b, c = make()
        ev(b, 'ask_rest', {'deadline': 5}, iid='i1', t=0)
        c.t = 2
        frac, text, _ = b.view().countdown
        self.assertEqual(text, '3 秒')
        self.assertAlmostEqual(frac, 0.6, places=2)
        ev(b, 'ask_expired', {}, iid='old')
        self.assertEqual(b.kind, 'ask')
        ev(b, 'ask_expired', {}, iid='i1')
        self.assertIsNone(b.kind)
        self.assertIn('没等到点头', b.view().message)

    def test_old_rest_started_does_not_hijack(self):
        b, _ = make()
        ev(b, 'ask_rest', {'deadline': 5}, iid='i2')
        ev(b, 'rest_started', {'deadline': 20}, iid='i1')
        self.assertEqual((b.kind, b.iid), ('ask', 'i2'))

    def test_calibration_flow_messages(self):
        b, _ = make(calibrated=False)
        ev(b, 'camera_status', {'stage': 'calibrated_straight'})
        self.assertTrue(b.calibrated['straight'])
        self.assertIn('低头', b.view().message)
        ev(b, 'camera_status', {'stage': 'calibration_retry'})
        self.assertEqual(b.view().message_kind, 'warn')
        ev(b, 'camera_status', {'stage': 'calibrated_down'})
        self.assertTrue(b.calibrated['down'])

    def test_recalibrating_straight_invalidates_down(self):
        b, _ = make()
        ev(b, 'camera_status', {'stage': 'calibrated_straight'})
        self.assertFalse(b.calibrated['down'])

    def test_pause_sensing_resets_calibration(self):
        b, _ = make()
        ev(b, 'sensing_changed', {'enabled': False})
        self.assertEqual(b.calibrated, {'straight': False, 'down': False})
        self.assertEqual(b._status()[0], '感知已暂停')

    def test_focus_completed_celebrates_before_break_clip(self):
        b, c = make()
        ev(b, 'focus_completed', {'completed': 1})
        ev(b, 'break_started', {'phase': 'short_break', 'deadline': 300})
        c.t = 1
        self.assertIn(b.choose_clip(), pb.POOLS['cheer'])
        c.t = 10
        self.assertIn(b.choose_clip(), pb.POOLS['yawn'])

    def test_disconnect_then_status(self):
        b, _ = make()
        ev(b, 'offline', {'code': 'backend_disconnected'})
        self.assertFalse(b.online)
        self.assertEqual(b._status(), ('后端已断开', 'warn'))
        self.assertEqual(ids(b.view().rows)[0], 'start')

    def test_fatal_error_drops_sensing(self):
        b, _ = make()
        ev(b, 'error', {'message': '摄像头中断，请检查连接后重新启动感知。', 'fatal': True})
        self.assertFalse(b.sensor)
        self.assertIn('断开', b.view().message)

    def test_quiet_gestures_do_not_interrupt_focus(self):
        b, c = make()
        ev(b, 'focus_started', {'deadline': 1500}, sid='s1')
        before = b.message
        ev(b, 'pet_stroked', {'quiet': True})
        self.assertIsNone(b.transient)
        self.assertEqual(b.message, before)
        ev(b, 'pet_stroked', {'quiet': False})
        self.assertIsNotNone(b.transient)

    def test_message_expires_back_to_hint(self):
        b, c = make()
        b.say('临时', 'ok', 3)
        c.t = 2
        self.assertEqual(b.view().message, '临时')
        c.t = 4
        self.assertNotEqual(b.view().message, '临时')

    def test_cup_progress_text_is_shown_and_debounced(self):
        b, c = make()
        ev(b, 'cup_invited', {'deadline': 10}, iid='i1')
        self.assertIn('递近镜头', b.view().message)               # 还没有进度时给默认说明
        ev(b, 'cup_progress', {'stage': 'baseline'}, iid='i1')
        self.assertIn('稳一下', b.view().message)
        c.t = 0.4                                                  # 没有杯子时 baseline 与 missing 来回切换
        ev(b, 'cup_progress', {'stage': 'missing'}, iid='i1')
        self.assertIn('稳一下', b.view().message)                  # 1.5 秒内不换字
        c.t = 0.9
        ev(b, 'cup_progress', {'stage': 'baseline'}, iid='i1')
        self.assertIn('稳一下', b.view().message)
        c.t = 2.0
        self.assertIn('稳一下', b.view().message)                  # 最后一次是 baseline，仍是它
        ev(b, 'cup_progress', {'stage': 'tracking'}, iid='i1')
        self.assertIn('递近一点', b.view().message)                # 有进展的阶段立刻显示

    def test_cup_progress_for_other_interaction_is_ignored(self):
        b, _ = make()
        ev(b, 'cup_invited', {'deadline': 10}, iid='i2')
        ev(b, 'cup_progress', {'stage': 'tracking'}, iid='old')
        self.assertIn('递近镜头', b.view().message)

    def test_cup_note_cleared_after_cheers(self):
        b, _ = make()
        ev(b, 'cup_invited', {'deadline': 10}, iid='i1')
        ev(b, 'cup_progress', {'stage': 'enlarged'}, iid='i1')
        ev(b, 'cup_cheers', {}, iid='i1')
        self.assertIsNone(b.kind)
        self.assertNotIn('保持这个距离', b.view().message)

    def test_cup_states_share_one_clip_pool(self):
        b, _ = make()
        ev(b, 'cup_preparing', {'deadline': 30}, iid='i1')
        self.assertEqual(b.logical_state(0), 'cup')
        ev(b, 'cup_invited', {'deadline': 10}, iid='i1')
        self.assertEqual(b.logical_state(0), 'cup')


class Rendering(unittest.TestCase):
    def test_every_state_renders_with_clickable_hits(self):
        b, c = make()
        for setup in (lambda: None,
                      lambda: ev(b, 'focus_started', {'deadline': 1500}, sid='s1'),
                      lambda: ev(b, 'ask_rest', {'deadline': 5}, iid='i1'),
                      lambda: ev(b, 'break_started', {'phase': 'long_break', 'deadline': 900})):
            setup()
            for compact in (False, True):
                b.compact = compact
                img, hits, pet = ui.render(b.view(), 1.25)
                self.assertGreater(img.height, 100)
                self.assertTrue(hits)
                for _, (x0, y0, x1, y1), _, _ in hits:
                    self.assertTrue(0 <= x0 < x1 <= img.width and 0 <= y0 < y1 <= img.height)

    def test_dark_and_light_both_render_and_differ(self):
        b, _ = make()
        try:
            light, hl, _ = ui.render(b.view(), 1.25, dark=False)
            dark, hd, _ = ui.render(b.view(), 1.25, dark=True)
        finally:
            ui.set_dark(False)
        self.assertEqual(light.size, dark.size)
        self.assertEqual([h[:2] for h in hl], [h[:2] for h in hd])      # 布局一致，只换配色
        mid = (light.width // 2, light.height - 120)
        self.assertGreater(sum(light.getpixel(mid)[:3]), sum(dark.getpixel(mid)[:3]) + 150)

    def test_panels_render_in_both_themes(self):
        stats_v, settings_v = ui.demo_panels()
        try:
            for dark in (False, True):
                for v in (stats_v, settings_v):
                    img, hits, _ = ui.render(v, 1.25, dark=dark)
                    self.assertTrue(hits)
                    for _, (x0, y0, x1, y1), _, _ in hits:
                        self.assertTrue(0 <= x0 < x1 <= img.width and 0 <= y0 < y1 <= img.height)
        finally:
            ui.set_dark(False)

    def test_rounded_mask_is_clean(self):
        import glass_kit as K
        m = K.smask(120, 44, 22)
        self.assertEqual(m.getpixel((60, 22)), 255)
        self.assertEqual(m.getpixel((0, 0)), 0)                 # 角上是透明的
        self.assertEqual(m.getpixel((60, 0)), 255)              # 上边中点不被削掉
        self.assertEqual(K.smask(30, 30, 15).getpixel((15, 15)), 255)

    def test_settings_rows_include_theme_cycle(self):
        b, _ = make()
        ids_ = [r[0] for r in b.settings_rows()]
        self.assertIn('set_theme', ids_)
        seen = []
        for _ in range(3):
            b.change_setting('set_theme')
            seen.append(b.cfg['theme'])
        self.assertEqual(seen, ['light', 'dark', 'auto'])

    def test_tabular_digits_do_not_shift_width(self):
        import glass_kit as K
        from PIL import Image
        f = K.font('num', 50, 300)
        widths = set()
        for text in ('11:11', '00:00', '88:88', '10:01'):
            img = Image.new('RGBA', (300, 90), (0, 0, 0, 0))
            K.draw_tabular(img, 150, 45, text, f, (0, 0, 0))
            box = img.getchannel('A').getbbox()
            widths.add(round((box[2] + box[0]) / 2))             # 视觉中心不随数字变化
        self.assertLessEqual(max(widths) - min(widths), 6)

    def test_hit_test_prefers_topmost(self):
        hits = [('a', (0, 0, 10, 10), True, ''), ('b', (5, 5, 15, 15), True, '')]
        self.assertEqual(ui.hit_test(hits, 7, 7)[0], 'b')
        self.assertEqual(ui.hit_test(hits, 2, 2)[0], 'a')
        self.assertIsNone(ui.hit_test(hits, 50, 50)[0])

    def test_dpi_scales_keep_hits_inside(self):
        b, _ = make()
        for scale in (1.0, 1.25, 1.5, 2.0):
            img, hits, _ = ui.render(b.view(), scale)
            for _, (x0, y0, x1, y1), _, _ in hits:
                self.assertTrue(x1 <= img.width and y1 <= img.height, scale)


if __name__ == '__main__':
    unittest.main()
