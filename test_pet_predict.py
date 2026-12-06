"""WP1 预测编码的确定性测试。"""
import unittest
from pet_predict import Predictor, UNKNOWN


class ColdStart(unittest.TestCase):
    def test_first_observation_has_no_prediction(self):
        p = Predictor()
        out = p.observe('疑似读书')
        self.assertIsNone(out['predicted'])
        self.assertEqual(out['conf'], 0.0)
        self.assertFalse(out['surprise'])

    def test_next_prediction_prefers_repeated_transition(self):
        p = Predictor()
        for _ in range(5):
            p.observe('疑似读书')
        out = p.predict()
        self.assertEqual(out[0], '疑似读书')
        self.assertGreater(out[1], 0.5)

    def test_unknown_is_not_evidence(self):
        p = Predictor()
        p.observe('疑似读书')
        before = dict(p.to_dict()['counts'])
        p.observe(UNKNOWN)
        p.observe(None)
        self.assertEqual(p.to_dict()['counts'], before)
        self.assertEqual(p.last, '疑似读书')


class Surprise(unittest.TestCase):
    def test_confident_switch_is_surprising(self):
        p = Predictor()
        for _ in range(6):
            p.observe('疑似读书')
        out = p.observe('疑似看屏幕')
        self.assertEqual(out['predicted'], '疑似读书')
        self.assertTrue(out['surprise'])
        self.assertGreaterEqual(out['conf'], 0.6)

    def test_low_confidence_switch_is_not_surprising(self):
        p = Predictor()
        for a, b in [('疑似读书', '疑似看屏幕'), ('疑似看屏幕', '疑似读书')] * 6:
            p.observe(a)
            p.observe(b)
        out = p.observe('疑似读书')
        self.assertFalse(out['surprise'])

    def test_surprises_are_counted(self):
        p = Predictor()
        for _ in range(6):
            p.observe('疑似读书')
        p.observe('疑似看屏幕')
        snap = p.snapshot()
        self.assertEqual(snap['surprises'], 1)
        self.assertEqual(snap['states'], ['疑似看屏幕', '疑似读书'])


class Accuracy(unittest.TestCase):
    def test_accuracy_none_before_two_observations(self):
        p = Predictor()
        self.assertIsNone(p.accuracy)
        p.observe('疑似读书')
        self.assertIsNone(p.accuracy)

    def test_stable_sequence_has_high_accuracy(self):
        p = Predictor()
        for _ in range(20):
            p.observe('疑似读书')
        self.assertGreater(p.accuracy, 0.7)


class Persistence(unittest.TestCase):
    def test_roundtrip_keeps_counts_and_prediction(self):
        p = Predictor()
        for _ in range(4):
            p.observe('疑似读书')
        restored = Predictor.from_dict(p.to_dict())
        self.assertEqual(restored.predict()[0], '疑似读书')
        self.assertEqual(restored.last, '疑似读书')


if __name__ == '__main__':
    unittest.main()
