"""偏好学习策略的确定性测试：不依赖麦克风、摄像头或真实时间。"""
import random
import unittest
from pet_policy import Policy, bucket_of, period_of, MIN_SAMPLES

NOW = 1767225600.0          # 2026-01-01 08:00 UTC，只用于日期衰减


def rng():
    return random.Random(7)


def policy(**kw):
    """单元测试默认关闭可塑性预算，隔离后验数学；预算另有专门测试。"""
    kw.setdefault('max_delta_p', 1.0)
    kw.setdefault('daily_update_cap', 1000)
    return Policy(**kw)


class Buckets(unittest.TestCase):
    def test_period_boundaries(self):
        self.assertEqual(period_of(3), '夜间')
        self.assertEqual(period_of(8), '清晨')
        self.assertEqual(period_of(11), '上午')
        self.assertEqual(period_of(15), '下午')
        self.assertEqual(period_of(20), '傍晚')
        self.assertEqual(period_of(23), '夜间')

    def test_unknown_activity_folds_to_other(self):
        self.assertEqual(bucket_of(15, '疑似读书'), '下午|疑似读书')
        self.assertEqual(bucket_of(15, '摇头'), '下午|其他')


class Posterior(unittest.TestCase):
    def test_prior_mean_is_moderate(self):
        p = policy(rng=rng())
        self.assertAlmostEqual(p.mean(15, '疑似读书'), 0.4, delta=.02)

    def test_accepts_raise_and_corrections_lower(self):
        p = policy(rng=rng())
        before = p.mean(15, '疑似读书')
        for _ in range(8):
            p.observe(15, '疑似读书', 1, NOW)
        higher = p.mean(15, '疑似读书', NOW)
        self.assertGreater(higher, before + .2)
        for _ in range(12):
            p.observe(15, '疑似读书', 0, NOW)
        self.assertLess(p.mean(15, '疑似读书', NOW), higher - .15)

    def test_timeout_is_not_a_reward(self):
        p = policy(rng=rng())
        p.observe(15, '疑似读书', 1, NOW)
        n_before = p.samples(15, '疑似读书')
        self.assertFalse(p.observe(15, '疑似读书', None, NOW))
        self.assertEqual(p.samples(15, '疑似读书'), n_before)

    def test_event_mapping(self):
        p = policy(rng=rng())
        self.assertTrue(p.update_from_event('rest_started', 15, '疑似读书', NOW))
        self.assertTrue(p.update_from_event('ask_corrected', 15, '疑似读书', NOW))
        self.assertFalse(p.update_from_event('ask_expired', 15, '疑似读书', NOW))
        self.assertFalse(p.update_from_event('activity_changed', 15, '疑似读书', NOW))


class Decisions(unittest.TestCase):
    def test_blocked_by_rule_never_asks(self):
        p = policy(rng=rng())
        for _ in range(30):
            out = p.decide(15, '疑似读书', NOW, allowed=False)
            self.assertEqual(out['action'], 'wait')
            self.assertEqual(out['reason'], 'blocked_by_rule')

    def test_high_acceptance_learns_to_ask(self):
        p = policy(explore=0.0, rng=rng())
        for _ in range(20):
            p.observe(15, '疑似读书', 1, NOW)
        self.assertEqual(p.decide(15, '疑似读书', NOW)['action'], 'ask')

    def test_many_corrections_learn_to_wait(self):
        p = policy(explore=0.0, rng=rng())
        for _ in range(25):
            p.observe(15, '疑似读书', 0, NOW)
        self.assertEqual(p.decide(15, '疑似读书', NOW)['action'], 'wait')

    def test_shadow_mode_is_flagged_but_still_decides(self):
        p = policy(shadow=True, explore=0.0, rng=rng())
        for _ in range(20):
            p.observe(15, '疑似读书', 1, NOW)
        out = p.decide(15, '疑似读书', NOW)
        self.assertTrue(out['shadow'])
        self.assertEqual(out['action'], 'ask')

    def test_cold_start_uses_rule_reason(self):
        p = policy(explore=0.0, rng=rng())
        out = p.decide(15, '疑似读书', NOW)
        self.assertEqual(out['reason'], 'rule_allowed')
        self.assertLess(p.samples(15, '疑似读书'), MIN_SAMPLES)


class Budget(unittest.TestCase):
    def test_novelty_raises_exploration(self):
        p = policy(explore=0.05)
        self.assertGreater(p.explore_rate(15, '疑似读书'), 0.2)
        for _ in range(4):
            p.observe(15, '疑似读书', 1, NOW)
        mid = p.explore_rate(15, '疑似读书')
        for _ in range(4):
            p.observe(15, '疑似读书', 1, NOW)
        self.assertLess(p.explore_rate(15, '疑似读书'), mid)

    def test_explicit_zero_disables_exploration(self):
        p = policy(explore=0.0)
        self.assertEqual(p.explore_rate(15, '疑似读书'), 0.0)

    def test_daily_update_cap_stops_learning(self):
        p = policy(daily_update_cap=3, max_delta_p=1.0, rng=rng())
        self.assertTrue(p.observe(15, '疑似读书', 1, NOW))
        self.assertTrue(p.observe(15, '疑似读书', 1, NOW))
        self.assertTrue(p.observe(15, '疑似读书', 1, NOW))
        self.assertFalse(p.observe(15, '疑似读书', 1, NOW))
        self.assertEqual(p.updates_today, 3)

    def test_delta_cap_freezes_bucket(self):
        p = policy(max_delta_p=0.10, min_budget_samples=3, daily_update_cap=100, rng=rng())
        for _ in range(8):
            p.observe(15, '疑似读书', 0, NOW)
        self.assertIn('下午|疑似读书', p.frozen)
        n = p.samples(15, '疑似读书')
        self.assertFalse(p.observe(15, '疑似读书', 0, NOW))
        self.assertEqual(p.samples(15, '疑似读书'), n)

    def test_new_day_resets_budget_and_freeze(self):
        p = policy(max_delta_p=0.1, min_budget_samples=3, daily_update_cap=2, rng=rng())
        p.observe(15, '疑似读书', 0, NOW)
        p.observe(15, '疑似读书', 0, NOW)
        self.assertEqual(p.updates_today, 2)
        nxt = NOW + 86400
        p.observe(15, '疑似读书', 1, nxt)
        self.assertEqual(p.updates_today, 1)

    def test_frozen_bucket_still_allows_decisions(self):
        p = policy(max_delta_p=0.1, min_budget_samples=2, rng=rng())
        for _ in range(5):
            p.observe(15, '疑似读书', 0, NOW)
        self.assertIn('下午|疑似读书', p.frozen)
        out = p.decide(15, '疑似读书', NOW)
        self.assertIn(out['action'], ('ask', 'wait'))

    def test_snapshot_exposes_budget(self):
        p = policy(daily_update_cap=2, rng=rng())
        p.observe(15, '疑似读书', 1, NOW)
        snap = p.snapshot()
        self.assertEqual(snap['budget']['updates_today'], 1)
        self.assertEqual(snap['budget']['cap'], 2)


class Decay(unittest.TestCase):
    def test_evidence_fades_toward_prior(self):
        p = policy(rng=rng())
        for _ in range(30):
            p.observe(15, '疑似读书', 1, NOW)
        strong = p.mean(15, '疑似读书', NOW)
        p._decay(NOW + 60 * 86400)      # 60 天后
        faded = p.mean(15, '疑似读书', NOW + 60 * 86400)
        self.assertLess(faded, strong)
        self.assertGreater(faded, 0.4)

    def test_snapshot_reports_buckets(self):
        p = policy(rng=rng())
        p.observe(15, '疑似读书', 1, NOW)
        snap = p.snapshot()
        self.assertIn('下午|疑似读书', snap['buckets'])
        self.assertEqual(snap['buckets']['下午|疑似读书']['n'], 1)


if __name__ == '__main__':
    unittest.main()
