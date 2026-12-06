"""WP3 台词资源与选择器测试。"""
import json
import random
import re
import tempfile
import unittest
from pathlib import Path

from pet_lines import Lines

ROOT = Path(__file__).resolve().parent
TONES = {'sweet', 'bratty', 'sleepy', 'proud', 'shy', 'deadpan'}
LEVELS = {'light', 'normal', 'serious'}


class Resource(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads((ROOT / 'persona_lines.json').read_text(encoding='utf-8'))

    def test_at_least_sixty_lines(self):
        self.assertGreaterEqual(len(self.rows), 60)

    def test_schema_and_coverage(self):
        self.assertEqual({r['tone'] for r in self.rows}, TONES)
        self.assertEqual({r['level'] for r in self.rows}, LEVELS)
        for event in ('rest_started', 'correction', 'focus_completed', 'pet'):
            self.assertGreaterEqual(sum(r['event'] == event for r in self.rows), 3)

    def test_text_limits(self):
        sample = dict(seconds=20, minutes=25, count=3)
        for r in self.rows:
            with self.subTest(text=r['text']):
                rendered = r['text'].format(**sample)
                self.assertLessEqual(len(rendered), 18)
                self.assertLessEqual(len(re.findall(r'\d+', rendered)), 1)
                self.assertNotIn('\n', rendered)

    def test_needs_are_declared_for_placeholders(self):
        for r in self.rows:
            holes = set(re.findall(r'\{(\w+)\}', r['text']))
            self.assertTrue(holes <= set(r.get('needs') or []), r['text'])


class Picking(unittest.TestCase):
    def setUp(self):
        self.lines = Lines(rng=random.Random(7))

    def test_unknown_event_returns_none(self):
        self.assertIsNone(self.lines.pick('no_such_event'))

    def test_returns_matching_event(self):
        got = self.lines.pick('rest_started', tone='sweet', level='light', data={})
        self.assertEqual(got['event'], 'rest_started')
        self.assertEqual(got['tone'], 'sweet')

    def test_missing_needs_are_skipped(self):
        for _ in range(20):
            got = self.lines.pick('focus_completed', tone='proud', data=None)
            self.assertIsNotNone(got)
            self.assertNotIn('{', got['text'])
        got = self.lines.pick('focus_completed', tone='proud', level='light', data={'minutes': 25})
        self.assertEqual(got['text'], '这轮 25 分钟没摸鱼')

    def test_render_uses_real_values(self):
        got = self.lines.pick('rest_started', tone='deadpan', level='normal', data={'seconds': 20})
        self.assertIn('20', got['text'])

    def test_no_repeat_within_five(self):
        seen = []
        for _ in range(6):
            got = self.lines.pick('pet', data={})
            seen.append(got['text'])
        for i in range(5):
            self.assertNotIn(seen[i], seen[i + 1:i + 5])

    def test_fallback_when_tone_has_no_match(self):
        got = self.lines.pick('break_started', tone='no_such_tone', data={})
        self.assertIsNotNone(got)
        self.assertEqual(got['event'], 'break_started')

    def test_level_preference_then_relax(self):
        got = self.lines.pick('pet', tone='sweet', level='serious', data={})
        self.assertEqual(got['level'], 'serious')
        relaxed = self.lines.pick('break_started', level='light', data={})
        self.assertIsNotNone(relaxed)

    def test_deterministic_with_same_seed(self):
        a = [Lines(rng=random.Random(3)).pick('pet', data={})['text'] for _ in range(3)]
        b = [Lines(rng=random.Random(3)).pick('pet', data={})['text'] for _ in range(3)]
        self.assertEqual(a, b)


class Robustness(unittest.TestCase):
    def test_corrupt_file_degrades_quietly(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'lines.json'
            path.write_text('{broken', encoding='utf-8')
            lines = Lines(path)
            self.assertTrue(lines.error)
            self.assertIsNone(lines.pick('pet'))

    def test_missing_file_degrades_quietly(self):
        lines = Lines(Path(tempfile.gettempdir()) / 'no_such_lines.json')
        self.assertEqual(lines.count(), 0)


if __name__ == '__main__':
    unittest.main()
