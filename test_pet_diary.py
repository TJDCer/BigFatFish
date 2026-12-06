"""WP5 回忆录与日结测试：合成记忆与合成日志，不读真实用户数据。"""
import json
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from pet_diary import Diary, FORBIDDEN_WORDS
from pet_memory import Memory

DAY = datetime(2026, 12, 6, 15, 20).timestamp()      # 本地 15:20
NINE = datetime(2026, 12, 6, 8, 30).timestamp()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.clock = [DAY]
        self.mem = Memory(self.dir / 'memory', now=lambda: self.clock[0])
        self.diary = Diary(self.mem, self.dir / 'logs', path=self.dir / 'diary.json',
                           now=lambda: self.clock[0])

    def tearDown(self):
        self.tmp.cleanup()

    def remember(self, kind, at):
        self.clock[0] = at
        self.mem.remember(kind, activity='疑似读书')
        self.clock[0] = DAY


class Recall(Base):
    def test_before_nine_is_silent(self):
        self.remember('rest', DAY - 3600)
        self.assertIsNone(self.diary.recall(NINE))

    def test_one_per_day(self):
        self.remember('rest', DAY - 3600)
        first = self.diary.recall()
        self.assertIsNotNone(first)
        self.assertIsNone(self.diary.recall())

    def test_next_day_can_recall_again(self):
        self.remember('rest', DAY - 3600)
        self.diary.recall()
        self.clock[0] = DAY + 86400
        self.mem.now = lambda: self.clock[0]
        self.diary.now = lambda: self.clock[0]
        self.assertIsNotNone(self.diary.recall())

    def test_text_only_uses_recorded_time_and_kind(self):
        self.remember('rest', DAY - 3600)
        got = self.diary.recall()
        self.assertIn('14:20', got['text'])      # 记录时间，不是当前时间
        self.assertIn('休息', got['text'])
        self.assertEqual(got['source'], 'rest')

    def test_empty_memory_returns_none(self):
        self.assertIsNone(self.diary.recall())

    def test_switch_off_silences(self):
        class P:
            switches = {'recall': False, 'daily': True}
        d = Diary(self.mem, self.dir / 'logs', persona=P(), path=self.dir / 'd.json',
                  now=lambda: self.clock[0])
        self.remember('rest', DAY - 3600)
        self.assertIsNone(d.recall())


class Daily(Base):
    def write_log(self, rows, day=None):
        path = self.dir / 'logs' / f"pet-{(day or date.fromtimestamp(DAY)).isoformat()}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('w', encoding='utf-8') as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
        return path

    def test_aggregates_facts(self):
        self.write_log([
            {'event': 'focus_segment', 'seconds': 1500},
            {'event': 'focus_segment', 'seconds': 1500},
            {'event': 'backend:focus_completed'},
            {'event': 'backend:focus_completed'},
            {'event': 'backend:ask_rest'}, {'event': 'backend:ask_rest'},
            {'event': 'backend:ask_rest'},
            {'event': 'backend:rest_started'},
            {'event': 'backend:ask_corrected'}, {'event': 'backend:ask_corrected'},
            {'event': 'backend:env_noise', 'score': 60},
            {'event': 'backend:env_noise', 'score': 70},
        ])
        lines = self.diary.daily()
        joined = ' | '.join(lines)
        self.assertIn('专注 50 分钟，完成 2 轮', joined)
        self.assertIn('我邀请 3 次，你接受 1 次', joined)
        self.assertIn('有 2 次你说先不打扰', joined)
        self.assertIn('环境安静度平均 65', joined)
        self.assertLessEqual(len(lines), 5)

    def test_no_log_returns_empty(self):
        self.assertEqual(self.diary.daily(), [])

    def test_no_advice_or_judgement(self):
        self.write_log([{'event': 'focus_segment', 'seconds': 600}])
        text = ' '.join(self.diary.daily())
        for word in FORBIDDEN_WORDS:
            self.assertNotIn(word, text)

    def test_corrupt_lines_are_ignored(self):
        path = self.write_log([{'event': 'focus_segment', 'seconds': 1200}])
        with path.open('a', encoding='utf-8') as f:
            f.write('not json\n')
        self.assertIn('专注 20 分钟', ' '.join(self.diary.daily()))

    def test_switch_off_returns_empty(self):
        class P:
            switches = {'recall': True, 'daily': False}
        self.write_log([{'event': 'focus_segment', 'seconds': 600}])
        d = Diary(self.mem, self.dir / 'logs', persona=P(), path=self.dir / 'd.json',
                  now=lambda: self.clock[0])
        self.assertEqual(d.daily(), [])

    def test_empty_day_has_no_lines(self):
        self.write_log([{'event': 'app_start'}])
        self.assertEqual(self.diary.daily(), [])


if __name__ == '__main__':
    unittest.main()
