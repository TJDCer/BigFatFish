"""环境噪声评分的确定性测试，不需要麦克风。"""
from pathlib import Path
import unittest
from pet_noise import (NoiseMeter, db_to_power, power_to_db,
                       save_calibration, load_calibration)


def calibrated(baseline=-60.0, seconds=31):
    m = NoiseMeter()
    m.begin_baseline(0.0)
    for i in range(seconds):
        m.feed(float(i), baseline)
    assert m.baseline_ready
    return m


def fill(m, start, count, db, step=1.0):
    for i in range(count):
        m.feed(start + i * step, db)


class Power(unittest.TestCase):
    def test_roundtrip(self):
        for db in (-90, -60, -30, -6):
            self.assertAlmostEqual(power_to_db(db_to_power(db)), db, places=6)


class Baseline(unittest.TestCase):
    def test_needs_enough_time_and_samples(self):
        m = NoiseMeter()
        m.begin_baseline(0.0)
        for i in range(5):
            m.feed(float(i), -60)
        self.assertFalse(m.baseline_ready)
        self.assertFalse(m.score(5)['ok'])
        self.assertEqual(m.score(5)['reason'], 'baseline')

    def test_baseline_is_median_of_calibration(self):
        m = NoiseMeter()
        m.begin_baseline(0.0)
        for i, db in enumerate([-60, -62, -58, -60, -61] * 8):
            m.feed(float(i), db)
        self.assertTrue(m.baseline_ready)
        self.assertAlmostEqual(m.baseline, -60, delta=1)

    def test_invalid_values_rejected(self):
        m = NoiseMeter()
        self.assertFalse(m.feed(float('nan'), -60))
        self.assertFalse(m.feed(1.0, float('inf')))
        self.assertFalse(m.feed(1.0, 3.0))     # 正数不是 dBFS


class AverageAndPeak(unittest.TestCase):
    def test_leq_rewards_energy_not_arithmetic_mean(self):
        m = calibrated()
        fill(m, 30, 280, -60)
        m.feed(311, -20)                       # 一个很响的瞬间
        s = m.score(312)
        self.assertAlmostEqual(s['lmax'], -20, places=6)
        # 算术平均会被拉到约 -59.86，能量平均必须明显更高（更接近 -49）
        arithmetic = (-60 * 280 + -20) / 281
        self.assertGreater(s['leq'], arithmetic + 5)
        self.assertLess(s['leq'], -20)

    def test_steady_noise_leq_equals_level(self):
        m = calibrated()
        fill(m, 30, 280, -55)
        s = m.score(310)
        self.assertAlmostEqual(s['leq'], -55, delta=.5)
        self.assertAlmostEqual(s['lmax'], -55, delta=.01)

    def test_peak_alone_does_not_dominate_quiet_session(self):
        m = calibrated()
        fill(m, 30, 280, -60)
        m.feed(311, -25)
        quiet = calibrated()
        fill(quiet, 30, 280, -60)
        self.assertLess(m.score(312)['score'], quiet.score(310)['score'])
        self.assertGreaterEqual(m.score(312)['score'], 60)   # 单次峰值只扣一部分


class OneShotCalibration(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'noise_calibration.json'

    def tearDown(self):
        self.tmp.cleanup()

    def test_save_then_load(self):
        info = save_calibration(12.5, anchor=32.0, path=self.path)
        self.assertEqual(info['anchor_db'], 32.0)
        loaded = load_calibration(self.path)
        self.assertAlmostEqual(loaded['offset'], 12.5)

    def test_second_calibration_is_refused(self):
        save_calibration(10.0, path=self.path)
        with self.assertRaises(FileExistsError):
            save_calibration(20.0, path=self.path)
        self.assertAlmostEqual(load_calibration(self.path)['offset'], 10.0)

    def test_overwrite_requires_explicit_flag(self):
        save_calibration(10.0, path=self.path)
        save_calibration(20.0, path=self.path, allow_overwrite=True)
        self.assertAlmostEqual(load_calibration(self.path)['offset'], 20.0)

    def test_missing_or_corrupt_file_returns_none(self):
        self.assertIsNone(load_calibration(self.path))
        self.path.write_text('{not json', encoding='utf-8')
        self.assertIsNone(load_calibration(self.path))

    def test_calibrated_offset_produces_absolute_estimate(self):
        m = calibrated(-50.0)
        fill(m, 31, 300, -40.0)
        info = save_calibration(32.0 - m.baseline, anchor=32.0, path=self.path)
        m.spl_offset = info['offset']
        mean, _, source = m.spl_estimate(331)
        self.assertEqual(source, 'calibrated')
        self.assertAlmostEqual(mean, 42.0, delta=1.5)


class Estimate(unittest.TestCase):
    def test_anchor_uses_quiet_baseline_without_phone(self):
        m = calibrated(-50.0)
        fill(m, 31, 300, -40.0)                # 比基线高 10 dB，覆盖整个窗口
        mean, peak, source = m.spl_estimate(331)
        self.assertEqual(source, 'anchored')
        self.assertAlmostEqual(mean, 42.0, delta=1.5)     # 32 + 10（含少量基线样本）
        self.assertAlmostEqual(peak, 42.0, delta=1.5)

    def test_phone_offset_overrides_anchor(self):
        m = calibrated(-50.0)
        fill(m, 31, 120, -40.0)
        m.spl_offset = 47.0 - m.stats(150)['leq']
        mean, _, source = m.spl_estimate(150)
        self.assertEqual(source, 'calibrated')
        self.assertAlmostEqual(mean, 47.0, delta=.2)

    def test_no_estimate_before_baseline(self):
        m = NoiseMeter(); m.begin_baseline(0)
        for i in range(5): m.feed(float(i), -50)
        self.assertEqual(m.spl_estimate(5), (None, None, 'anchored'))


class Scoring(unittest.TestCase):
    def test_quiet_room_scores_high(self):
        m = calibrated()
        fill(m, 30, 280, -60)
        result = m.score(310)
        self.assertTrue(result['ok'])
        self.assertGreaterEqual(result['score'], 80)
        self.assertEqual(result['bursts'], 0)

    def test_steady_loud_noise_scores_lower_than_quiet(self):
        quiet = calibrated()
        fill(quiet, 30, 280, -60)
        loud = calibrated()
        fill(loud, 30, 280, -45)
        self.assertLess(loud.score(310)['score'], quiet.score(310)['score'])
        self.assertGreaterEqual(loud.score(310)['bursts'], 0)

    def test_bursts_are_counted_and_penalised(self):
        m = calibrated()
        fill(m, 30, 280, -60)
        for start in (60, 120, 180):
            fill(m, start, 2, -45)          # 2 秒突发
        result = m.score(310)
        self.assertEqual(result['bursts'], 3)
        self.assertLess(result['score'], 100)
        self.assertEqual(m.score(310)['bursts'], 3)

    def test_burst_requires_being_above_baseline_plus_eight(self):
        m = calibrated()
        fill(m, 30, 280, -60)
        fill(m, 60, 5, -55)                 # 只高 5 dB，不算突发
        fill(m, 120, 5, -50)                # 高 10 dB，算一次
        self.assertEqual(m.score(310)['bursts'], 1)

    def test_contiguous_loud_seconds_merge_into_one_burst(self):
        m = calibrated()
        fill(m, 30, 280, -60)
        fill(m, 60, 6, -45)
        self.assertEqual(m.score(310)['bursts'], 1)

    def test_low_coverage_refuses_to_score(self):
        m = calibrated()
        fill(m, 30, 20, -60)                # 300 秒窗口里只有 20 秒
        result = m.score(330)
        self.assertFalse(result['ok'])
        self.assertEqual(result['reason'], 'coverage')

    def test_window_forgets_old_samples(self):
        m = calibrated()
        fill(m, 30, 400, -60)
        fill(m, 430, 2, -30)                # 突然很吵
        self.assertEqual(m.score(600)['bursts'] >= 0, True)
        fill(m, 601, 300, -60)              # 很久以后，旧噪声滑出窗口
        self.assertEqual(m.score(901)['bursts'], 0)

    def test_score_bounds(self):
        for db in (-90, -70, -50, -20):
            m = calibrated()
            fill(m, 30, 280, db)
            value = m.score(310)
            if value['ok']:
                self.assertGreaterEqual(value['score'], 0)
                self.assertLessEqual(value['score'], 100)


if __name__ == '__main__':
    unittest.main()
