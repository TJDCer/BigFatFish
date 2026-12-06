import unittest
from fish_gaze import GazeMap, eye_features

class GazeTests(unittest.TestCase):
    def test_affine_calibration(self):
        m = GazeMap()
        m.fit([([x,y],(.1+.6*x,.2+.5*y)) for x,y in [(0,0),(1,0),(1,1),(0,1),(.5,.5)]])
        x,y = m.predict([.5,.5])
        self.assertAlmostEqual(x,.4)
        self.assertAlmostEqual(y,.45)
        self.assertEqual(m.predict([100,-100]),(1.,0.))

    def test_flat_calibration_rejected(self):
        with self.assertRaises(ValueError):
            GazeMap().fit([([.5,.5],(x,y)) for x,y in [(0,0),(1,1),(0,1)]])

    def test_missing_iris(self):
        self.assertIsNone(eye_features([]))
