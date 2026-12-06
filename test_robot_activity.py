import unittest
from robot_activity import Activity


class ActivityTests(unittest.TestCase):
    def setUp(self):
        self.a = Activity()

    def tick(self, t, faces=1, yaw=0, up=True, closed=0, meditation=False):
        return self.a.update(t, faces, yaw, up, closed, meditation)

    def confirm(self, up):
        for t in (0,.2,.4): label=self.tick(t,up=up)
        self.assertEqual(label,'疑似看屏幕' if up else '疑似读书')

    def test_quick_pose_and_noisy_transition(self):
        self.confirm(True)
        self.assertEqual(self.tick(.5,up=False),'疑似看屏幕')
        self.assertEqual(self.tick(.6),'疑似看屏幕')
        for t in (.7,.8,.9): self.assertEqual(self.tick(t,up=False),'疑似看屏幕')
        self.assertEqual(self.tick(1.1,up=False),'疑似读书')

    def test_head_and_eyes_must_be_observed(self):
        for key,label in [({'up':None},'头姿未确定'),({'closed':None},'眼部未看清'),({'yaw':float('nan')},'头姿未确定'),({'faces':2},'多人入镜'),({'faces':0},'未见人脸')]:
            with self.subTest(key=key):
                self.a = Activity(); self.confirm(False)
                self.assertEqual(self.tick(.45, **{'up':False, **key}),label)
                self.assertEqual(self.tick(.5,up=False),'低头中')

    def test_blink_keeps_only_valid_pose(self):
        self.confirm(False)
        for t,duration in ((.45,.01),(.55,.11)):
            self.assertEqual(self.tick(t,up=False,closed=duration),'疑似读书')
        self.assertEqual(self.tick(.6,up=False),'疑似读书')
        self.assertEqual(self.tick(.7,up=None,closed=.1),'闭眼')
        self.assertEqual(self.tick(.8,up=False),'低头中')

    def test_longer_closure_not_reading_no_inferred_meditation(self):
        self.confirm(False)
        self.assertEqual(self.tick(.5,up=False,closed=.05),'疑似读书')
        self.assertEqual(self.tick(.9,up=False,closed=.45),'闭眼')
        self.assertEqual(self.tick(1.1,up=False,closed=2,meditation=True),'持续闭眼')
        self.assertEqual(self.a.update(1.2,1,0,False,2.1),'持续闭眼')
        self.assertEqual(self.tick(1.3,up=False),'低头中')

    def test_absence_not_confirmed_until_continuous(self):
        self.assertEqual([self.tick(i/2,faces=0,closed=None) for i in range(7)],['未见人脸']*6+['可能离座'])
        self.assertEqual(self.tick(3.5,faces=2),'多人入镜')
        self.assertEqual(self.tick(4,faces=0),'未见人脸')
        self.assertEqual(self.tick(8,faces=0),'未见人脸')

    def test_stale_or_reversed_time_never_resurrects_pose(self):
        self.confirm(True)
        self.assertEqual(self.tick(2),'平视中')
        self.assertEqual(self.tick(.2),'平视中')
        self.assertEqual(self.tick(float('nan')),'未知')

    def test_shake(self):
        for t,y in [(0,.2),(.1,.2),(.2,0),(.3,-.2)]:
            self.assertNotEqual(self.tick(t,yaw=y),'摇头')
        self.assertEqual(self.tick(.4,yaw=.2),'摇头')

    def test_shake_interruptions(self):
        for key in ({'faces':0},{'yaw':None},{'closed':None}):
            self.a = Activity()
            self.tick(0,yaw=.2); self.tick(.2,yaw=-.2); self.tick(.3,**key)
            self.assertNotEqual(self.tick(.4,yaw=.2),'摇头')
        self.a=Activity(); self.tick(0,yaw=.2); self.tick(.2,yaw=-.2)
        self.assertNotEqual(self.tick(.9,yaw=.2),'摇头')
        self.a=Activity()
        for t,y in [(0,.2),(.4,0),(.8,-.2),(1.2,0),(1.6,.2)]:
            self.assertNotEqual(self.tick(t,yaw=y),'摇头')


if __name__=='__main__': unittest.main()
