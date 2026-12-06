"""WP8 四幕人格回放的确定性验收（黑箱，不依赖 Tk 或摄像头）。"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENTRY = ROOT / '大肥鱼.py'


def run(name):
    proc = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(ENTRY),
                           '--mode', 'replay', '--persona',
                           '--replay', str(ROOT / 'replays' / name)],
                          capture_output=True, text=True, encoding='utf-8',
                          cwd=ROOT, timeout=30)
    rows = [json.loads(line) for line in proc.stdout.splitlines()]
    return proc.returncode, rows


class Emotion(unittest.TestCase):
    def test_accepting_rest_raises_valence_and_reaches_proud(self):
        code, rows = run('persona_emotion.jsonl')
        self.assertEqual(code, 0)
        moods = [r['payload'] for r in rows if r['event'] == 'persona_mood']
        self.assertGreaterEqual(len(moods), 3)
        self.assertGreater(moods[-1]['valence'], moods[0]['valence'])
        self.assertGreaterEqual(moods[-1]['valence'], 0.45)
        self.assertGreaterEqual(moods[-1]['arousal'], 0.60)

    def test_lines_reference_rest_event(self):
        _, rows = run('persona_emotion.jsonl')
        lines = [r['payload'] for r in rows if r['event'] == 'persona_line']
        self.assertTrue(lines)
        self.assertTrue(all(l['source_event'] == 'rest_started' for l in lines))


class Correction(unittest.TestCase):
    def test_correction_gesture_valence_and_quiet(self):
        code, rows = run('persona_correction.jsonl')
        self.assertEqual(code, 0)
        gestures = [r for r in rows if r['event'] == 'persona_gesture']
        self.assertEqual(len(gestures), 1)
        self.assertEqual(gestures[0]['payload']['seconds'], 3)
        moods = [r['payload'] for r in rows if r['event'] == 'persona_mood']
        self.assertLess(moods[-1]['valence'], 0)
        self.assertTrue(any(r['event'] == 'ask_suppressed' for r in rows))

    def test_correction_line_uses_retreat_seconds(self):
        _, rows = run('persona_correction.jsonl')
        line = next(r['payload'] for r in rows if r['event'] == 'persona_line')
        self.assertIn('3', line['text'])


class Growth(unittest.TestCase):
    def test_two_focus_rounds_reach_sixty_satiety(self):
        code, rows = run('persona_growth.jsonl')
        self.assertEqual(code, 0)
        growth = [r['payload'] for r in rows if r['event'] == 'growth_changed']
        self.assertEqual(len(growth), 2)
        self.assertAlmostEqual(growth[-1]['satiety'], 60.0, places=1)
        self.assertAlmostEqual(growth[-1]['intimacy'], 2.0, places=1)

    def test_growth_never_decreases(self):
        _, rows = run('persona_growth.jsonl')
        growth = [r['payload']['satiety'] for r in rows if r['event'] == 'growth_changed']
        self.assertEqual(growth, sorted(growth))


class Recall(unittest.TestCase):
    def test_rest_replay_produces_traceable_line(self):
        code, rows = run('persona_recall.jsonl')
        self.assertEqual(code, 0)
        lines = [r['payload'] for r in rows if r['event'] == 'persona_line']
        self.assertTrue(lines)
        self.assertEqual(lines[0]['source_event'], 'rest_started')
        self.assertTrue('秒' in lines[0]['text'] or '休息' in lines[0]['text'])


class Determinism(unittest.TestCase):
    def test_each_replay_is_byte_identical_twice(self):
        for name in ('persona_emotion.jsonl', 'persona_correction.jsonl',
                     'persona_growth.jsonl', 'persona_recall.jsonl'):
            with self.subTest(name=name):
                first = run(name)
                second = run(name)
                self.assertEqual(first, second)


if __name__ == '__main__':
    unittest.main()
