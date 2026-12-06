"""WP4 元认知置信度的确定性测试。"""
import unittest
from pet_metacog import Metacog


class Cases(unittest.TestCase):
    def setUp(self):
        self.m = Metacog()

    def test_no_face_is_low_and_blocks(self):
        out = self.m.assess(faces=0, eyes=None, calibrated=True)
        self.assertEqual(out['reason'], 'no_face')
        self.assertLess(out['confidence'], 0.5)
        self.assertFalse(out['allow_ask'])

    def test_multiple_faces_blocks(self):
        out = self.m.assess(faces=2, eyes=True, calibrated=True)
        self.assertEqual(out['reason'], 'multiple_faces')
        self.assertFalse(out['allow_ask'])

    def test_not_calibrated_blocks(self):
        out = self.m.assess(faces=1, eyes=True, calibrated=False)
        self.assertEqual(out['reason'], 'not_calibrated')
        self.assertFalse(out['allow_ask'])

    def test_eyes_unknown_blocks(self):
        out = self.m.assess(faces=1, eyes=None, calibrated=True)
        self.assertEqual(out['reason'], 'eyes_unknown')
        self.assertFalse(out['allow_ask'])

    def test_stale_gap_blocks(self):
        out = self.m.assess(faces=1, eyes=True, calibrated=True, gap=1.2)
        self.assertEqual(out['reason'], 'stale')
        self.assertFalse(out['allow_ask'])

    def test_good_view_allows(self):
        out = self.m.assess(faces=1, eyes=True, calibrated=True, gap=0.1)
        self.assertEqual(out['reason'], 'ok')
        self.assertGreaterEqual(out['confidence'], 0.7)
        self.assertTrue(out['allow_ask'])

    def test_prediction_confidence_adds_evidence(self):
        low = self.m.assess(faces=1, eyes=True, calibrated=True, pred_conf=0.0)
        high = self.m.assess(faces=1, eyes=True, calibrated=True, pred_conf=0.9)
        self.assertGreater(high['confidence'], low['confidence'])
        self.assertLessEqual(high['confidence'], 0.95)

    def test_threshold_is_configurable(self):
        strict = Metacog(ask_threshold=0.9)
        out = strict.assess(faces=1, eyes=True, calibrated=True, pred_conf=0.0)
        self.assertEqual(out['reason'], 'ok')
        self.assertFalse(out['allow_ask'])


class Labels(unittest.TestCase):
    def test_describe_covers_all_reasons(self):
        m = Metacog()
        for kw, reason in [
            (dict(faces=0), 'no_face'), (dict(faces=3), 'multiple_faces'),
            (dict(faces=1, calibrated=False), 'not_calibrated'),
            (dict(faces=1, eyes=None, calibrated=True), 'eyes_unknown'),
            (dict(faces=1, eyes=True, calibrated=True, gap=2), 'stale'),
        ]:
            out = m.assess(**kw)
            self.assertEqual(out['reason'], reason)
            self.assertTrue(Metacog.describe(out))

    def test_hint_is_chinese_text(self):
        out = Metacog().assess(faces=1, eyes=None, calibrated=True)
        self.assertTrue(out['hint'])
        self.assertNotIn('unknown', out['hint'].lower())


if __name__ == '__main__':
    unittest.main()
