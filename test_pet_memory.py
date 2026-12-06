"""WP2 记忆组件的确定性测试：临时目录 + 注入时钟，不触碰真实用户数据。"""
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from pet_memory import Memory

DAY = 1780000000.0            # 固定时间戳，避免依赖当前日期


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.clock = [DAY]
        self.mem = Memory(self.dir, now=lambda: self.clock[0])

    def tearDown(self):
        self.tmp.cleanup()

    def lines(self):
        files = sorted(self.dir.glob('*.jsonl'))
        out = []
        for f in files:
            out += [json.loads(x) for x in f.read_text(encoding='utf-8').splitlines()]
        return out


class Recording(Base):
    def test_remember_writes_and_recalls(self):
        self.mem.remember('activity', activity='疑似读书')
        got = self.mem.recall('activity')
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]['activity'], '疑似读书')
        self.assertTrue(self.lines())

    def test_refuses_media_fields(self):
        for field in ('image', 'frame', 'landmarks', 'audio'):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.mem.remember('activity', **{field: 'x'})

    def test_unicode_roundtrip(self):
        self.mem.remember('rest', reason='用户说在看书', note='下午·疑似读书')
        record = self.mem.recall('rest')[0]
        self.assertEqual(record['reason'], '用户说在看书')
        self.assertIn('疑似读书', self.lines()[-1]['note'])

    def test_bad_kind_rejected(self):
        with self.assertRaises(ValueError):
            self.mem.remember('')


class Windows(Base):
    def test_recall_filters_by_window(self):
        self.mem.remember('activity', activity='A')
        self.clock[0] += 100
        self.mem.remember('activity', activity='B')
        self.assertEqual([r['activity'] for r in self.mem.recall('activity', seconds=50)], ['B'])
        self.assertEqual(len(self.mem.recall('activity', seconds=150)), 2)

    def test_count_and_since_last(self):
        self.mem.remember('rest')
        self.clock[0] += 30
        self.mem.remember('rest')
        self.assertEqual(self.mem.count('rest', 60), 2)
        self.assertEqual(self.mem.count('rest', 10), 1)
        self.assertAlmostEqual(self.mem.since_last('rest'), 0.0, places=3)
        self.assertIsNone(self.mem.since_last('correction'))

    def test_recall_is_newest_first_and_limited(self):
        for i in range(5):
            self.clock[0] = DAY + i
            self.mem.remember('activity', seq=i)
        got = self.mem.recall('activity', limit=3)
        self.assertEqual([r['seq'] for r in got], [4, 3, 2])

    def test_ring_is_bounded(self):
        mem = Memory(self.dir, now=lambda: self.clock[0], ring_limit=5)
        for i in range(12):
            self.clock[0] = DAY + i
            mem.remember('activity', seq=i)
        self.assertEqual(len(mem.ring), 5)
        self.assertEqual(mem.recall('activity')[0]['seq'], 11)


class Consolidation(Base):
    def _old_file(self, days_ago):
        day = date.fromtimestamp(DAY) - timedelta(days=days_ago)
        (self.dir / f'{day.isoformat()}.jsonl').write_text('{"kind":"x"}\n', encoding='utf-8')
        return day

    def test_prunes_only_expired_files(self):
        old = self._old_file(20)
        recent = self._old_file(3)
        self.mem.remember('activity', activity='今天')
        stats = self.mem.consolidate()
        self.assertIn(f'{old.isoformat()}.jsonl', stats['removed'])
        self.assertTrue((self.dir / f'{recent.isoformat()}.jsonl').exists())
        self.assertEqual(stats['kept'], 2)      # 3 天前 + 今天

    def test_missing_directory_is_safe(self):
        mem = Memory(self.dir / 'nope', now=lambda: self.clock[0])
        self.assertEqual(mem.consolidate()['removed'], [])


class Robustness(Base):
    def test_corrupt_line_is_ignored_on_disk(self):
        self.mem.remember('activity', activity='A')
        path = next(self.dir.glob('*.jsonl'))
        with path.open('a', encoding='utf-8') as f:
            f.write('not json\n')
        # 磁盘坏行不影响内存回忆，也不抛异常。
        self.assertEqual(len(self.mem.recall('activity')), 1)

    def test_unwritable_directory_does_not_raise(self):
        blocker = self.dir / 'file'
        blocker.write_text('x', encoding='utf-8')
        mem = Memory(blocker / 'sub', now=lambda: self.clock[0])
        record = mem.remember('activity', activity='A')
        self.assertTrue(record.get('_file_error'))
        self.assertEqual(len(mem.recall('activity')), 1)   # 仍可在会话内回忆


if __name__ == '__main__':
    unittest.main()
