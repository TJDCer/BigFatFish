"""提醒、统计、设置的确定性测试。"""
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

import pet_reminders as pr
import pet_settings as ps
import pet_stats as st


def run(rem, seconds, focusing=True, activity='', step=1.0, start=0.0):
    """推进 seconds 秒，返回触发的提醒列表。"""
    out, t = [], start
    while t <= start + seconds:
        got = rem.tick(t, focusing, activity)
        if got:
            out.append((round(t - start), got[0]))
        t += step
    return out


class Reminders(unittest.TestCase):
    def test_water_after_interval_of_focus_only(self):
        rem = pr.Reminders(water=True, water_minutes=10, eye=False, distract=False)
        self.assertEqual(run(rem, 599), [])
        self.assertEqual([k for _, k in run(rem, 5, start=600)], ['water'])

    def test_paused_time_does_not_count(self):
        rem = pr.Reminders(water=True, water_minutes=10, eye=False, distract=False)
        run(rem, 500)
        run(rem, 5000, focusing=False, start=500)      # 暂停很久
        self.assertEqual(run(rem, 50, start=5500), [])  # 总专注 550 秒，还不到 600
        self.assertEqual([k for _, k in run(rem, 100, start=5550)], ['water'])

    def test_long_gap_is_not_counted(self):
        rem = pr.Reminders(water=True, water_minutes=10, eye=False, distract=False)
        rem.tick(0, True)
        rem.tick(3600, True)                             # 电脑休眠一小时
        self.assertLess(rem.focus_total, 10)

    def test_eye_reminder_every_twenty_minutes(self):
        rem = pr.Reminders(water=False, eye=True, distract=False)
        hits = run(rem, 41 * 60, step=5.0)
        self.assertEqual([k for _, k in hits], ['eye', 'eye'])
        self.assertAlmostEqual(hits[1][0] - hits[0][0], 1200, delta=10)

    def test_switches_off(self):
        rem = pr.Reminders(water=False, eye=False, distract=False)
        self.assertEqual(run(rem, 3600, step=5.0, activity='可能离座'), [])

    def test_away_nudge_once_then_cooldown(self):
        rem = pr.Reminders(water=False, eye=False, distract=True)
        hits = run(rem, 200, activity='可能离座')
        self.assertEqual([(t, k) for t, k in hits][0][1], 'away')
        self.assertEqual(sum(1 for _, k in hits if k == 'away'), 1)
        self.assertGreaterEqual(hits[0][0], pr.AWAY_AFTER)

    def test_short_absence_ignored(self):
        rem = pr.Reminders(water=False, eye=False, distract=True)
        self.assertEqual(run(rem, 20, activity='未见人脸'), [])

    def test_returning_resets_away_timer(self):
        rem = pr.Reminders(water=False, eye=False, distract=True)
        run(rem, 30, activity='可能离座')
        run(rem, 5, activity='疑似读书', start=31)
        self.assertEqual(run(rem, 30, activity='可能离座', start=40), [])

    def test_closed_eyes_nudge(self):
        rem = pr.Reminders(water=False, eye=False, distract=True)
        hits = run(rem, 60, activity='持续闭眼')
        self.assertEqual(hits[0][1], 'closed')

    def test_no_distraction_nudges_when_not_focusing(self):
        rem = pr.Reminders(water=False, eye=False, distract=True)
        self.assertEqual(run(rem, 300, focusing=False, activity='可能离座'), [])

    def test_reconfigure_water_interval(self):
        rem = pr.Reminders(water=True, water_minutes=45, eye=False, distract=False)
        run(rem, 100)
        rem.configure(water_minutes=10)
        self.assertEqual([k for _, k in run(rem, 700, start=101)], ['water'])


class Settings(unittest.TestCase):
    def test_roundtrip_and_atomic_write(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 's.json'
            cfg = dict(ps.DEFAULTS, x=100, y=-50, compact=True, preset='深度 45 / 10')
            self.assertTrue(ps.save(cfg, path))
            self.assertFalse(path.with_suffix('.tmp').exists())
            self.assertEqual(ps.load(path)['preset'], '深度 45 / 10')
            self.assertEqual((ps.load(path)['x'], ps.load(path)['y']), (100, -50))

    def test_corrupt_and_hostile_values_fall_back(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 's.json'
            path.write_text('{ not json', encoding='utf-8')
            self.assertEqual(ps.load(path), ps.DEFAULTS)
            path.write_text(json.dumps(dict(x='a', y=1, compact='yes', water_minutes=99999,
                                            preset='不存在', pin=1)), encoding='utf-8')
            got = ps.load(path)
            self.assertIsNone(got['x'])                       # x 非法，位置整体作废
            self.assertEqual(got['compact'], ps.DEFAULTS['compact'])
            self.assertEqual(got['water_minutes'], ps.DEFAULTS['water_minutes'])
            self.assertEqual(got['preset'], ps.DEFAULTS['preset'])
            self.assertIs(got['pin'], True)                   # 1 不是布尔值，沿用默认

    def test_theme_is_validated(self):
        self.assertEqual(ps.sanitize({'theme': 'dark'})['theme'], 'dark')
        self.assertEqual(ps.sanitize({'theme': 'neon'})['theme'], 'auto')
        self.assertEqual(ps.sanitize({'theme': 5})['theme'], 'auto')

    def test_missing_file(self):
        self.assertEqual(ps.load(Path('不存在') / 'x.json'), ps.DEFAULTS)

    def test_backend_config_matches_backend_validation(self):
        from fish_config import load_config
        for name in ps.PRESETS:
            cfg = ps.backend_config(dict(ps.DEFAULTS, preset=name))
            with tempfile.TemporaryDirectory() as d:
                path = Path(d) / 'c.json'
                path.write_text(json.dumps(cfg), encoding='utf-8')
                self.assertEqual(load_config(path)['focus_seconds'], cfg['focus_seconds'])


def write_day(folder, day, segments, completed=0):
    lines = [json.dumps({'event': 'focus_segment', 'seconds': s}) for s in segments]
    lines += [json.dumps({'event': 'backend:focus_completed'})] * completed
    lines.append('这行不是 JSON')
    (Path(folder) / f'pet-{day.isoformat()}.jsonl').write_text('\n'.join(lines), encoding='utf-8')


class Stats(unittest.TestCase):
    def test_week_totals_and_streak(self):
        today = date(2026, 12, 6)
        with tempfile.TemporaryDirectory() as d:
            write_day(d, today, [600, 300], completed=1)
            write_day(d, today - timedelta(days=1), [1500], completed=1)
            write_day(d, today - timedelta(days=2), [90])
            write_day(d, today - timedelta(days=4), [3000])
            got = st.load_stats(d, today)
        self.assertEqual(got['today_seconds'], 900)
        self.assertEqual(got['today_rounds'], 1)
        self.assertEqual(got['week_seconds'], 900 + 1500 + 90 + 3000)
        self.assertEqual(got['streak'], 3)
        self.assertEqual(got['best'][1], 3000)

    def test_today_below_threshold_does_not_break_streak(self):
        today = date(2026, 12, 6)
        with tempfile.TemporaryDirectory() as d:
            write_day(d, today, [10])
            write_day(d, today - timedelta(days=1), [900])
            self.assertEqual(st.load_stats(d, today)['streak'], 1)

    def test_empty_and_missing_folder(self):
        today = date(2026, 12, 6)
        self.assertEqual(st.load_stats(Path('不存在的目录'), today)['week_seconds'], 0)
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(st.load_stats(d, today)['streak'], 0)

    def test_ignores_stray_files_and_bad_numbers(self):
        today = date(2026, 12, 6)
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'pet-垃圾.jsonl').write_text('{}', encoding='utf-8')
            (Path(d) / f'pet-{today.isoformat()}.jsonl').write_text(
                json.dumps({'event': 'focus_segment', 'seconds': 'abc'}) + '\n' +
                json.dumps({'event': 'focus_segment', 'seconds': -5}) + '\n' +
                json.dumps({'event': 'focus_segment', 'seconds': 60}), encoding='utf-8')
            self.assertEqual(st.load_stats(d, today)['today_seconds'], 60)


if __name__ == '__main__':
    unittest.main()
