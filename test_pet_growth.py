"""WP4 养成数值测试：无惩罚、无衰减、有每日上限。"""
import json
import tempfile
import unittest
from pathlib import Path

from pet_growth import Growth, LEVELS, level_for

DAY = 1780000000.0


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'growth.json'
        self.clock = [DAY]
        self.g = Growth(self.path, now=lambda: self.clock[0])

    def tearDown(self):
        self.tmp.cleanup()


class Satiety(Base):
    def test_focus_minutes_add_1_2_each(self):
        self.assertAlmostEqual(self.g.on_focus_minutes(10), 12.0, places=2)
        self.assertAlmostEqual(self.g.satiety, 12.0, places=2)

    def test_daily_cap_sixty(self):
        self.g.on_focus_minutes(25)
        self.g.on_focus_minutes(25)
        self.g.on_focus_minutes(25)      # 已到 60 上限
        self.assertAlmostEqual(self.g.satiety, 60.0, places=2)
        self.assertAlmostEqual(self.g.on_focus_minutes(10), 0.0, places=2)

    def test_cap_resets_next_day(self):
        self.g.on_focus_minutes(50)
        self.clock[0] += 86400
        self.assertGreater(self.g.on_focus_minutes(10), 0)

    def test_clamped_at_hundred(self):
        for _ in range(6):
            self.clock[0] += 86400
            self.g.on_focus_minutes(50)
        self.assertLessEqual(self.g.satiety, 100.0)

    def test_feed_does_not_change_numbers(self):
        before = (self.g.satiety, self.g.intimacy)
        self.g.feed()
        self.assertEqual((self.g.satiety, self.g.intimacy), before)
        self.assertEqual(self.g.counts['feed'], 1)


class Intimacy(Base):
    def test_rest_adds_two(self):
        self.g.on_rest()
        self.assertAlmostEqual(self.g.intimacy, 2.0, places=2)

    def test_focus_completed_adds_one(self):
        self.g.on_focus_minutes(1)
        self.assertAlmostEqual(self.g.intimacy, 1.0, places=2)

    def test_pet_every_ten_adds_one(self):
        for _ in range(9):
            self.g.on_pet()
        self.assertAlmostEqual(self.g.intimacy, 0.0, places=2)
        self.g.on_pet()
        self.assertAlmostEqual(self.g.intimacy, 1.0, places=2)

    def test_preference_adds_three(self):
        self.g.on_preference()
        self.assertAlmostEqual(self.g.intimacy, 3.0, places=2)

    def test_never_decreases_with_time(self):
        self.g.on_rest()
        self.clock[0] += 90 * 86400
        self.assertAlmostEqual(self.g.intimacy, 2.0, places=2)
        self.assertAlmostEqual(self.g.satiety, 0.0, places=2)


class Levels(unittest.TestCase):
    def test_seven_levels_and_boundaries(self):
        self.assertEqual(len(LEVELS), 7)
        self.assertEqual(level_for(0)[1], '合租室友')
        self.assertEqual(level_for(7.9)[1], '合租室友')
        self.assertEqual(level_for(8)[1], '点头之交')
        self.assertEqual(level_for(100)[1], '家人')

    def test_snapshot_reports_level(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            g = Growth(Path(tmp) / 'g.json', now=lambda: DAY)
            for _ in range(10):
                g.on_preference()
            snap = g.snapshot()
            self.assertEqual(snap['level'], 3)      # 30 点 → 第 3 级
            self.assertEqual(snap['level_name'], '饭搭子')


class Persistence(Base):
    def test_roundtrip(self):
        self.g.on_focus_minutes(20)
        self.g.on_rest()
        self.g._save(self.clock[0] + 10)
        again = Growth(self.path, now=lambda: self.clock[0] + 10)
        self.assertAlmostEqual(again.satiety, self.g.satiety, places=1)
        self.assertAlmostEqual(again.intimacy, self.g.intimacy, places=1)

    def test_corrupt_file_safe(self):
        self.path.write_text('{broken', encoding='utf-8')
        g = Growth(self.path, now=lambda: DAY)
        self.assertTrue(g.load_error)
        self.assertEqual((g.satiety, g.intimacy), (0.0, 0.0))

    def test_clear_resets(self):
        self.g.on_rest()
        self.g.clear()
        self.assertFalse(self.path.exists())
        self.assertEqual(self.g.snapshot()['level'], 1)


if __name__ == '__main__':
    unittest.main()
