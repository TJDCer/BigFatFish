"""WP6 巩固与偏好提议的确定性测试。"""
import json
import tempfile
import unittest
from pathlib import Path

from pet_memory import Memory
from pet_consolidate import Consolidator

DAY = 1780000000.0
NOON = DAY + 15 * 3600          # 某天 15:00 附近


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.clock = [NOON]
        self.mem = Memory(self.dir / 'memory', now=lambda: self.clock[0])
        self.con = Consolidator(self.mem, self.dir / 'prefs', now=lambda: self.clock[0])

    def tearDown(self):
        self.tmp.cleanup()

    def correction(self, days_ago=0, hour=15, activity='疑似读书'):
        self.clock[0] = NOON - days_ago * 86400
        self.mem.remember('correction', hour=hour, activity=activity)
        self.clock[0] = NOON


class Evidence(Base):
    def test_three_corrections_across_two_days_creates_proposal(self):
        for days_ago in (0, 1, 1):
            self.correction(days_ago)
        made = self.con.propose()
        self.assertEqual(len(made), 1)
        self.assertEqual(made[0]['bucket'], '下午|疑似读书')
        self.assertEqual(made[0]['count'], 3)
        self.assertEqual(made[0]['days'], 2)

    def test_single_day_is_not_enough(self):
        for _ in range(3):
            self.correction(0)
        self.assertEqual(self.con.propose(), [])

    def test_too_few_corrections_is_not_enough(self):
        self.correction(0)
        self.correction(1)
        self.assertEqual(self.con.propose(), [])

    def test_records_without_hour_are_ignored(self):
        self.mem.remember('correction', activity='疑似读书')
        self.assertEqual(self.con.propose(), [])


class Lifecycle(Base):
    def _make(self):
        for days_ago in (0, 1, 2):
            self.correction(days_ago)
        return self.con.propose()[0]

    def test_accept_marks_proposal(self):
        p = self._make()
        self.assertEqual(self.con.accept(p['id']), '下午|疑似读书')
        self.assertEqual(self.con.pending(), [])
        self.assertEqual(self.con.propose(), [])

    def test_decline_suppresses_for_a_week(self):
        p = self._make()
        self.con.decline(p['id'])
        self.assertEqual(self.con.propose(), [])
        self.clock[0] += 8 * 86400
        self.assertEqual(len(self.con.propose()), 1)

    def test_propose_is_idempotent_while_pending(self):
        self._make()
        self.assertEqual(self.con.propose(), [])
        self.assertEqual(len(self.con.pending()), 1)

    def test_proposals_are_persisted(self):
        self._make()
        data = json.loads((self.dir / 'prefs' / 'proposals.json').read_text(encoding='utf-8'))
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]['status'], 'pending')

    def test_expired_proposal_is_not_pending(self):
        self._make()
        self.clock[0] += 20 * 86400
        self.assertEqual(self.con.pending(), [])


class Daily(Base):
    def test_consolidate_prunes_memory_and_reports(self):
        for days_ago in (0, 1, 2):
            self.correction(days_ago)
        old = self.mem._path(__import__('datetime').date.fromtimestamp(NOON - 30 * 86400))
        old.write_text('{"kind":"x"}\n', encoding='utf-8')
        stats = self.con.consolidate()
        self.assertEqual(stats['proposals'], 1)
        self.assertEqual(stats['pending'], 1)
        self.assertIn(old.name, stats['memory']['removed'])

    def test_missing_files_are_safe(self):
        empty = Consolidator(self.mem, self.dir / 'nope', now=lambda: self.clock[0])
        self.assertEqual(empty.pending(), [])
        self.assertEqual(empty.propose(), [])


if __name__ == '__main__':
    unittest.main()
