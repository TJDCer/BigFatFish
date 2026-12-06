"""专注时间与本地日志的确定性测试，不需要摄像头、界面或第三方库。"""
import json
import tempfile
from pathlib import Path
import unittest

from pet_log import SessionLog, FocusTracker, fmt_duration


class Durations(unittest.TestCase):
    def test_format(self):
        self.assertEqual(fmt_duration(0), '00:00')
        self.assertEqual(fmt_duration(61), '01:01')
        self.assertEqual(fmt_duration(3661), '1:01:01')


class Logging(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.clock = [0.]
        self.log = SessionLog(self.dir, lambda: self.clock[0])
        self.focus = FocusTracker(self.log, lambda: self.clock[0])

    def tearDown(self):
        self.tmp.cleanup()

    def records(self):
        files = sorted(self.dir.glob('*.jsonl'))
        self.assertTrue(files)
        return [json.loads(line) for line in files[-1].read_text(encoding='utf-8').splitlines()]

    def test_only_focusing_unpaused_time_counts(self):
        self.focus.update('idle', False, None, 0)
        self.focus.update('focusing', False, 's1', 10)      # begins at 10
        self.clock[0] = 70
        self.focus.update('focusing', False, 's1', 70)      # still running
        self.assertEqual(self.focus.running(70), 60)
        self.focus.update('focusing', True, 's1', 70)       # micro-rest pause closes 60s
        self.assertAlmostEqual(self.log.focus_total, 60)
        self.clock[0] = 100
        self.focus.update('focusing', True, 's1', 100)      # paused: no counting
        self.assertEqual(self.focus.running(100), 0)
        self.focus.update('focusing', False, 's1', 190)     # resumed at 190
        self.clock[0] = 200
        self.focus.update('short_break', False, 's1', 200)
        self.assertAlmostEqual(self.log.focus_total, 70)
        self.assertAlmostEqual(self.focus.today(200), 70)

    def test_break_and_idle_closed_without_counting(self):
        self.focus.update('short_break', False, 's1', 0)
        self.clock[0] = 300
        self.focus.update('short_break', False, 's1', 300)
        self.focus.update('idle', False, None, 300)
        self.assertEqual(self.log.focus_total, 0)

    def test_segments_are_persisted_and_reloaded_for_today_total(self):
        self.focus.update('focusing', False, 's1', 0)
        self.clock[0] = 25
        self.focus.update('focusing', True, 's1', 25)
        self.focus.close(25)
        records = self.records()
        self.assertTrue(any(r['event'] == 'focus_segment' and r.get('seconds') == 25 for r in records))
        self.assertTrue(any(r['event'] == 'focus_started_log' for r in records))
        reopened = SessionLog(self.dir, lambda: self.clock[0])
        self.assertAlmostEqual(reopened.focus_total, 25)

    def test_log_never_contains_image_fields(self):
        self.log.event('backend:activity_changed', t=1.2, activity='疑似读书')
        self.log.add_focus(5, reason='paused', t=2, session='s1')
        for rec in self.records():
            for key in ('image', 'frame', 'landmarks', 'photo'):
                self.assertNotIn(key, rec)

    def test_unknown_fields_are_dropped(self):
        self.log.event('ui_command', t=0, name='ask', secret='不该写入')
        rec = self.records()[-1]
        self.assertEqual(rec['name'], 'ask')
        self.assertNotIn('secret', rec)

    def test_bad_log_directory_does_not_raise(self):
        bad = SessionLog(self.dir / 'file.txt', lambda: 0)
        (self.dir / 'file.txt').write_text('not a dir', encoding='utf-8')
        self.assertFalse(bad.event('x'))
        self.assertEqual(bad.add_focus(0), 0.0)

    def test_session_switch_closes_previous_segment(self):
        self.focus.update('focusing', False, 's1', 0)
        self.clock[0] = 30
        self.focus.update('focusing', False, 's2', 30)
        self.assertAlmostEqual(self.log.focus_total, 30)
        self.assertEqual(self.focus.session, 's2')


if __name__ == '__main__':
    unittest.main()
