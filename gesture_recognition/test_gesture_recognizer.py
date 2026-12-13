"""直接运行即可，无摄像头、无第三方依赖。"""
import unittest
from unittest.mock import Mock
from dataclasses import replace
# PyCharm 可按包加载测试，直接运行脚本时则从同目录导入。
if __package__:
    from . import gesture_recognizer as g
else:
    import gesture_recognizer as g


def hand(side, n, offset):
    sign = 1 if side == "Left" else -1
    pts = [(0,110,0), (-41,81,0), (-62,46,0), (-38,29,12), (-9,25,15)]
    for i, x in enumerate((-48,-16,16,48)):
        pts.extend([(x,0,0), (x,-40,0)])
        pts.extend([(x,-70,0),(x,-91,0)] if i < n else
                   [(x,-26,26),(x,-4,23)])
    return g.Hand(side,.99,tuple((offset+sign*x, y+150,z) for x,y,z in pts))


def pair(n):
    return [hand("Left",n//5,150),hand("Right",n%5,450)]


class Tests(unittest.TestCase):
    def test_regions(self):
        from types import SimpleNamespace as NS
        from unittest.mock import patch
        def observation(hand, offset):
            points = [NS(x=(x-offset)/360,y=y/400,z=z/360) for x,y,z in hand.points]
            return NS(multi_hand_landmarks=[NS(landmark=points)],
                      multi_handedness=[NS(classification=[NS(label=hand.side,score=hand.score)])])
        r = g.GestureRecognizer.__new__(g.GestureRecognizer)
        r.filter = g.Stability()
        r.model = Mock()
        r.model.process.return_value = NS(multi_hand_landmarks=[],multi_handedness=[])
        r.rescue = Mock()
        a,b = pair(6)
        r.rescue.model.process.side_effect = [observation(a,0),observation(b,240)]*5
        from unittest.mock import MagicMock
        frame = MagicMock(shape=(400,600,3))
        cv = Mock()
        cv.cvtColor.return_value = frame
        with patch.dict("sys.modules", {"cv2":cv}):
            results = [r.process(frame,mirrored=True) for _ in range(7)]
        self.assertEqual(results[0].reason,"Detected 0/2 hands")
        self.assertEqual(results[-1].stable,6)
        self.assertIn("Same label",g.classify([a,a])[1])

    def check(self, hands, expected=g.UNKNOWN):
        self.assertEqual(g.classify(hands)[0], expected)

    def test_digits(self):
        for n in range(10):
            with self.subTest(n=n):
                self.check(pair(n), n)

    def test_positions(self):
        for n in range(10):
            self.check([hand("Right", n%5,150),hand("Left", n//5,450)],n)

    def test_mirror(self):
        import sys
        from unittest.mock import patch
        cv = Mock()
        model = Mock()
        model.process.return_value.multi_hand_landmarks = []
        model.process.return_value.multi_handedness = []
        r = g.GestureRecognizer.__new__(g.GestureRecognizer)
        r.model, r.filter = model, g.Stability()
        frame = Mock(shape=(480,640,3))
        cv.flip.return_value = frame
        with patch.dict(sys.modules, {"cv2":cv}):
            r.process(frame)
            r.process(frame, mirrored=True)
            cv.flip.assert_called_once_with(frame,1)

    def test_missing(self):
        a,b = pair(8)
        for hands in ([],[a],[b],[a,a],[a,replace(b,score=.5)],
                      [a,replace(b,points=b.points[:-1])],
                      [a,replace(b,points=(None,)+b.points[1:])],
                      [a,replace(b,points=((float("nan"),0,0),)+b.points[1:])]):
            self.check(hands)

    def test_overlap(self):
        self.check([hand("Left",1,150),hand("Right",3,165)])

    def test_boundary(self):
        a,b = pair(1)
        p = list(b.points)
        p[7:9] = [(498,88,20),(498,73,35)]
        self.check([a,replace(b,points=p)])
        self.check(pair(0),0)
        self.check(pair(1),1)

    def test_invalid(self):
        a,b = pair(1)
        self.check([hand("Left",2,150),b])
        p = list(b.points)
        p[4] = (580,150,0)
        self.check([a,replace(b,points=p)])
        self.check([a,replace(b,points=b.points[:5]+pair(0)[1].points[5:9]+pair(2)[1].points[9:])])

    def test_stability(self):
        f = g.Stability()
        u = g.UNKNOWN
        self.assertEqual([f.update(x).stable for x in [0]*5+[1,u]+[1]*5],
                         [u]*4+[0]+[u]*6+[1])

    def test_camera(self):
        for opened in (False,True):
            cv, factory = Mock(), Mock()
            cam = cv.VideoCapture.return_value
            cam.isOpened.return_value = opened
            cam.read.return_value = (False,None)
            with self.assertRaises(RuntimeError):
                g.preview(backend=cv,factory=factory)
            cam.release.assert_called_once()
            cv.destroyAllWindows.assert_called_once()
            if opened:
                factory.return_value.close.assert_called_once()
            else:
                factory.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)


