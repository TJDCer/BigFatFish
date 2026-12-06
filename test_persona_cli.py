"""WP6 后端开关验收：确定性、关闭等价、只追加事件。"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENTRY = ROOT / '大肥鱼.py'
REPLAY = ROOT / 'replays' / 'nod.jsonl'


def run(*extra):
    proc = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(ENTRY),
                           '--mode', 'replay', *extra],
                          capture_output=True, text=True, encoding='utf-8',
                          cwd=ROOT, timeout=30)
    return proc.returncode, [json.loads(line) for line in proc.stdout.splitlines()]


def without_persona(rows):
    """剥离新增事件与 ready 上的 persona 标记，剩下的必须与关闭时逐事件一致。"""
    out = []
    for row in rows:
        if row['event'].startswith('persona_') or row['event'].startswith('growth_'):
            continue
        row = json.loads(json.dumps(row))
        if row['event'] == 'ready':
            row['payload'].pop('persona', None)
        out.append(row)
    return out


class Acceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.off_code, cls.off = run('--replay', str(REPLAY))
        cls.on_code, cls.on = run('--persona', '--replay', str(REPLAY))
        cls.on_code2, cls.on2 = run('--persona', '--replay', str(REPLAY))

    def test_exit_codes(self):
        self.assertEqual((self.off_code, self.on_code, self.on_code2), (0, 0, 0))

    def test_replay_is_deterministic(self):
        self.assertEqual(self.on, self.on2)

    def test_switch_off_matches_baseline_event_by_event(self):
        self.assertEqual(without_persona(self.on), self.off)

    def test_only_appends_new_events(self):
        extra = [r for r in self.on if r['event'] not in {o['event'] for o in self.off}]
        self.assertTrue(extra)
        self.assertTrue(all(r['event'].startswith(('persona_', 'growth_')) for r in extra))

    def test_persona_events_carry_source_and_reason(self):
        lines = [r for r in self.on if r['event'] == 'persona_line']
        moods = [r for r in self.on if r['event'] == 'persona_mood']
        growth = [r for r in self.on if r['event'] == 'growth_changed']
        self.assertTrue(lines and moods and growth)
        self.assertTrue(all(r['payload'].get('source_event') for r in lines))
        self.assertTrue(all(r['payload'].get('reason') for r in moods))

    def test_ready_flag_only_when_enabled(self):
        self.assertNotIn('persona', self.off[0]['payload'])
        self.assertTrue(self.on[0]['payload']['persona'])

    def test_growth_event_reports_level(self):
        growth = next(r for r in self.on if r['event'] == 'growth_changed')
        self.assertIn('level_name', growth['payload'])
        self.assertIn('satiety', growth['payload'])


if __name__ == '__main__':
    unittest.main()
