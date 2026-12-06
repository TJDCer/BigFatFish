"""WP6 人格运行时的确定性测试（无 Tk、无摄像头、不写真实文件）。"""
import tempfile
import unittest
from pathlib import Path
from random import Random

from pet_runtime import PersonaRuntime

DAY = 1780000000.0


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.clock = [DAY]
        self.rt = PersonaRuntime(self.dir, now=lambda: self.clock[0],
                                 persist=False, rng=Random(0))

    def tearDown(self):
        self.tmp.cleanup()

    def feed(self, name, t, **payload):
        self.clock[0] = DAY + t
        event = dict(v=1, event=name, t=t, payload=payload,
                     interaction_id=payload.pop('iid', None))
        return self.rt.feed(event, t)


class Events(Base):
    def test_rest_produces_mood_line_and_growth(self):
        out = self.feed('rest_started', 0, iid='r1')
        names = [e['event'] for e in out]
        self.assertIn('persona_mood', names)
        self.assertIn('persona_line', names)
        self.assertIn('growth_changed', names)
        growth = next(e for e in out if e['event'] == 'growth_changed')
        self.assertAlmostEqual(growth['payload']['intimacy'], 2.0, places=2)

    def test_focus_completion_adds_satiety_30(self):
        out = self.feed('focus_completed', 0, completed=1)
        growth = next(e for e in out if e['event'] == 'growth_changed')
        self.assertAlmostEqual(growth['payload']['satiety'], 30.0, places=2)

    def test_correction_triggers_gesture_and_line(self):
        self.feed('rest_started', 0, iid='r1')
        out = self.feed('ask_corrected', 120, iid='r1')
        names = [e['event'] for e in out]
        self.assertIn('persona_gesture', names)
        self.assertIn('persona_line', names)

    def test_lines_are_throttled_to_one_per_minute(self):
        first = self.feed('rest_started', 0, iid='a')
        second = self.feed('pet_stroked', 10)
        self.assertEqual(sum(e['event'] == 'persona_line' for e in first), 1)
        self.assertEqual(sum(e['event'] == 'persona_line' for e in second), 0)
        later = self.feed('pet_stroked', 70)
        self.assertEqual(sum(e['event'] == 'persona_line' for e in later), 1)

    def test_unrelated_event_is_ignored(self):
        self.assertEqual(self.feed('cup_cheers', 0), [])


class Determinism(Base):
    def test_same_sequence_twice_is_identical(self):
        def run():
            rt = PersonaRuntime(self.dir, now=lambda: DAY, persist=False, rng=Random(0))
            result = []
            for t, name, payload in ((0, 'rest_started', dict(iid='a')),
                                     (10, 'focus_completed', dict(completed=1)),
                                     (80, 'ask_corrected', dict(iid='b'))):
                result += rt.feed(dict(v=1, event=name, t=t, payload=payload), t)
            return result
        self.assertEqual(run(), run())

    def test_no_files_written_in_shadow_mode(self):
        self.feed('rest_started', 0, iid='r1')
        self.feed('focus_completed', 100, completed=1)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), [])


class Level(Base):
    def test_confidence_controls_line_level(self):
        self.rt.confidence = 0.95
        out = self.feed('rest_started', 0, iid='a')
        line = next(e for e in out if e['event'] == 'persona_line')
        self.assertEqual(line['payload']['level'], 'light')

        other = PersonaRuntime(self.dir, now=lambda: DAY, persist=False,
                               rng=Random(0), confidence=0.2)
        out = other.feed(dict(v=1, event='rest_started', t=0, payload={}), 0)
        line = next(e for e in out if e['event'] == 'persona_line')
        self.assertEqual(line['payload']['level'], 'serious')

    def test_snapshot_exposes_mood_and_growth(self):
        self.feed('rest_started', 0, iid='a')
        snap = self.rt.snapshot()
        self.assertIn('mood', snap)
        self.assertIn('growth', snap)
        self.assertIn('tone', snap)


if __name__ == '__main__':
    unittest.main()
