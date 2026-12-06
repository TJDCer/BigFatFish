"""WP3 显著性门控的确定性测试。"""
import unittest
from pet_salience import Salience


class Basics(unittest.TestCase):
    def test_first_event_is_novel_and_passes(self):
        s = Salience()
        out = s.score('长时间闭眼', 0)
        self.assertGreater(out['novelty'], 0)
        self.assertTrue(out['gate'])

    def test_score_is_bounded(self):
        s = Salience()
        for _ in range(50):
            s.note_interaction('长时间闭眼', now=0, corrected=True)
        out = s.score('长时间闭眼', 0)
        self.assertLessEqual(out['score'], 1.0)
        self.assertGreaterEqual(out['score'], 0.0)


class Habituation(unittest.TestCase):
    def test_repeats_within_window_reduce_score(self):
        s = Salience()
        scores = []
        for i in range(4):
            s.note_event('长时间闭眼', now=i)
            scores.append(s.score('长时间闭眼', i)['score'])
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertGreater(scores[0], scores[-1])

    def test_floor_prevents_complete_ignoring(self):
        s = Salience()
        for i in range(12):
            s.note_event('长时间闭眼', now=i)
        out = s.score('长时间闭眼', 11)
        self.assertGreaterEqual(out['habituation'], 0.4)

    def test_after_window_habituation_recovers(self):
        s = Salience()
        for i in range(5):
            s.note_event('长时间闭眼', now=i)
        low = s.score('长时间闭眼', 5)['score']
        later = s.score('长时间闭眼', 5 + 120)['score']
        self.assertGreater(later, low)


class Sensitization(unittest.TestCase):
    def test_correction_raises_score_for_that_kind(self):
        plain = Salience(); plain.note_event('长时间闭眼', now=0)
        corrected = Salience(); corrected.note_event('长时间闭眼', now=0)
        corrected.note_interaction('长时间闭眼', now=0, corrected=True)
        self.assertGreater(corrected.score('长时间闭眼', 0)['score'],
                           plain.score('长时间闭眼', 0)['score'])

    def test_corrections_are_capped(self):
        s = Salience()
        for _ in range(10):
            s.note_interaction('长时间闭眼', now=0, corrected=True)
        out = s.score('长时间闭眼', 0)
        self.assertLessEqual(out['sensitization'], 1.6)


class Gap(unittest.TestCase):
    def test_longer_silence_raises_gap_bonus(self):
        s = Salience()
        s.note_interaction('x', now=0)
        near = s.score('长时间闭眼', 60)['gap']
        far = s.score('长时间闭眼', 1200)['gap']
        self.assertGreater(far, near)
        self.assertLessEqual(far, 0.2)

    def test_interaction_resets_gap(self):
        s = Salience()
        s.note_interaction('x', now=0)
        s.score('长时间闭眼', 1000)
        s.note_interaction('x', now=1000)
        self.assertAlmostEqual(s.score('长时间闭眼', 1000)['gap'], 0.0, places=3)


class Independence(unittest.TestCase):
    def test_kinds_do_not_share_habituation(self):
        s = Salience()
        for i in range(5):
            s.note_event('长时间闭眼', now=i)
        other = s.score('离开座位', 5)
        self.assertEqual(other['recent'], 0)
        self.assertGreater(other['novelty'], 0)

    def test_gate_threshold_is_respected(self):
        s = Salience(gate=0.99)
        s.note_event('长时间闭眼', now=0)
        self.assertFalse(s.score('长时间闭眼', 0)['gate'])


if __name__ == '__main__':
    unittest.main()
