"""WP1/WP2 人格层测试：注入时钟与临时文件，不依赖 Tk、摄像头或真实用户数据。"""
import json
import tempfile
import unittest
from pathlib import Path

from pet_persona import Mood, Persona

DAY = 1780000000.0


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'persona.json'
        self.clock = [DAY]
        self.p = Persona(self.path, now=lambda: self.clock[0])

    def tearDown(self):
        self.tmp.cleanup()

    def feed(self, name, t=None, **payload):
        if t is not None:
            self.clock[0] = DAY + t
        event = dict(event=name, payload=payload)
        if 'iid' in payload:
            event['interaction_id'] = payload['iid']
        return self.p.observe(event, self.clock[0])


class MoodMath(unittest.TestCase):
    def test_clamp_ranges(self):
        m = Mood(arousal=5, valence=-9, energy=3, focus=-2).clamped()
        self.assertEqual((m.arousal, m.valence, m.energy, m.focus), (1.0, -1.0, 1.0, 0.0))

    def test_default_mood(self):
        m = Mood()
        self.assertEqual(m.as_dict(), dict(arousal=0.5, valence=0.0, energy=0.8, focus=0.5))


class Rules(Base):
    def test_unknown_event_is_ignored(self):
        self.assertEqual(self.feed('nonsense_event', 1), [])

    def test_activity_event_emits_mood(self):
        out = self.feed('activity_changed', 0, activity='疑似读书')
        self.assertEqual([e['event'] for e in out], ['persona_mood'])

    def test_rest_raises_valence_and_energy_once_per_id(self):
        p = self.p
        before = p.mood()
        out = self.feed('rest_started', 0, iid='r1')
        self.assertEqual([e['event'] for e in out], ['persona_mood'])
        self.assertGreater(p.mood().valence, before.valence)
        self.assertGreater(p.mood().energy, before.energy)
        self.assertEqual(self.feed('rest_started', 5, iid='r1'), [])   # 同一轮不重复加

    def test_correction_lowers_valence_and_requests_retreat(self):
        self.feed('rest_started', 0, iid='r1')
        v0 = self.p.mood().valence
        out = self.feed('ask_corrected', 40)
        names = [e['event'] for e in out]
        self.assertIn('persona_gesture', names)
        self.assertLess(self.p.mood().valence, v0)
        gesture = next(e for e in out if e['event'] == 'persona_gesture')
        self.assertEqual(gesture['payload']['seconds'], 3.0)

    def test_pet_cap_is_five_per_minute(self):
        for i in range(8):
            self.feed('pet_stroked', i)
        self.assertEqual(len(self.p.pet_times), 5)
        self.assertLessEqual(self.p.mood().valence, 0.15 + 1e-9)

    def test_activity_moves_focus(self):
        self.feed('activity_changed', 0, activity='疑似读书')
        self.assertGreater(self.p.mood().focus, 0.5)
        self.feed('activity_changed', 120, activity='可能离座')
        self.assertLess(self.p.mood().focus, 0.7)

    def test_return_after_long_absence_raises_arousal(self):
        self.feed('activity_changed', 0, activity='可能离座')
        a0 = self.p.mood().arousal
        self.feed('activity_changed', 900, activity='疑似读书')
        self.assertGreater(self.p.mood().arousal, a0)


class Throttle(Base):
    def test_two_updates_within_thirty_seconds_emit_once(self):
        first = self.feed('rest_started', 0, iid='a')
        second = self.feed('pet_stroked', 5)
        self.assertEqual(len(first), 1)
        self.assertEqual(second, [])
        later = self.feed('pet_stroked', 40)
        self.assertEqual([e['event'] for e in later], ['persona_mood'])


class Persistence(Base):
    def test_roundtrip_keeps_mood_and_switches(self):
        self.feed('rest_started', 0, iid='r1')
        self.p.switches['daily'] = False
        self.p._save(self.clock[0] + 10)
        again = Persona(self.path, now=lambda: self.clock[0] + 10)
        self.assertGreater(again.mood().valence, 0)
        self.assertFalse(again.switches['daily'])

    def test_corrupt_file_is_skipped_without_crash(self):
        self.path.write_text('{broken', encoding='utf-8')
        p = Persona(self.path, now=lambda: DAY)
        self.assertTrue(p.load_error)
        self.assertEqual(p.mood().as_dict(), Mood().as_dict())

    def test_clear_removes_file_and_resets(self):
        self.feed('rest_started', 0, iid='r1')
        self.p.clear()
        self.assertFalse(self.path.exists())
        self.assertEqual(self.p.mood().as_dict(), Mood().as_dict())

    def test_offline_decay_moves_valence_toward_zero(self):
        data = dict(version=1, mood=dict(arousal=.6, valence=.6, energy=.5, focus=.8),
                    switches=dict(recall=True, daily=True), sources=[],
                    last_update=DAY, last_interaction=None, focus_since=None, absence_since=None)
        self.path.write_text(json.dumps(data), encoding='utf-8')
        later = Persona(self.path, now=lambda: DAY + 10 * 3600)
        self.assertLess(later.mood().valence, 0.6)
        self.assertGreater(later.mood().valence, 0)


class Expression(Base):
    def test_tone_and_speed_by_mood(self):
        self.p.mood_state = Mood(arousal=.9, valence=.8, energy=.9, focus=.8)
        self.assertEqual(self.p.tone(), 'proud')
        self.assertGreater(self.p.speed(), 1.0)
        self.p.mood_state = Mood(arousal=.2, valence=0, energy=.2, focus=.3)
        self.assertEqual(self.p.tone(), 'sleepy')
        self.assertLessEqual(self.p.speed(), 1.0)

    def test_snapshot_has_sources(self):
        self.feed('rest_started', 0, iid='r1')
        snap = self.p.snapshot()
        self.assertIn('mood', snap)
        self.assertTrue(snap['sources'])
        self.assertEqual(snap['sources'][-1]['event'], 'rest_started')


class Decay(Base):
    def test_energy_drains_while_focusing(self):
        self.feed('focus_started', 0)
        e0 = self.p.mood().energy
        for minute in range(1, 26):
            self.p.tick(DAY + minute * 60)
        self.assertLess(self.p.mood().energy, e0)
        self.assertGreaterEqual(e0 - self.p.mood().energy, 0.10)


if __name__ == '__main__':
    unittest.main()
