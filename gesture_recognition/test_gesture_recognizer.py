"""直接运行即可，无摄像头、无第三方依赖。"""
import unittest
from unittest.mock import Mock
from dataclasses import replace
# PyCharm 可按包加载测试，直接运行脚本时则从同目录导入。
if __package__:
    from . import gesture_recognizer as g
else:
    import gesture_recognizer as g


def hand(n, sign=1):
    # 合成 21 点，沿 x 轴翻转模拟另一只手。
    thumb = [(-38,78,0),(-60,58,0),(-83,38,0),(-106,18,0)] if n in (5,6,8) else [
        (-41,81,0),(-62,46,0),(-38,29,12),(-9,25,15)]
    p = [(0,110,0), *thumb]
    active = {1:[0],2:[0,1],3:[0,1,2],4:range(4),5:range(4),6:[3],8:[0]}.get(n,[])
    for i,x in enumerate((-48,-16,16,48)):
        p.extend([(x,0,0),(x,-40,0)])
        p.extend([(x,-70,0),(x,-91,0)] if i in active else [(x,-26,26),(x,-4,23)])
    if n == 7:
        p[4] = (-35,-48,45)
        p[7:9] = [(-43,-57,24),(-37,-60,44)]
        p[11:13] = [(-21,-57,24),(-27,-60,44)]
    if n == 9:
        p[6:9] = [(-48,-54,0),(-48,-53,30),(-48,-32,36)]
    return g.Hand("Left" if sign==1 else "Right",.95,tuple((x*sign+160,y+150,z) for x,y,z in p))


class Tests(unittest.TestCase):
    def test_digits(self):
        for n in range(10):
            for sign in (-1,1):
                with self.subTest(n=n,sign=sign):
                    self.assertEqual(g.classify([hand(n,sign)])[0],n)

    def test_missing(self):
        for hands in ([],[hand(1),hand(2)],[replace(hand(2),points=hand(2).points[:-1])]):
            self.assertEqual(g.classify(hands)[0],g.UNKNOWN)

    def test_invalid(self):
        for point in (None,(float("nan"),1,2),hand(3).points[7]):
            p=list(hand(3).points)
            p[8]=point
            self.assertEqual(g.classify([replace(hand(3),points=p)])[0],g.UNKNOWN)

    def test_unsupported(self):
        p=hand(1).points[:5]+hand(6).points[5:]
        self.assertEqual(g.classify([replace(hand(1),points=p)])[0],g.UNKNOWN)

    def test_boundary(self):
        p=list(hand(1).points)
        p[7:9]=[(112,88,20),(112,73,35)]
        self.assertEqual(g.classify([replace(hand(1),points=p)])[0],g.UNKNOWN)

    def test_rotation_scale(self):
        for n in range(10):
            p=tuple((2*y,-2*x,2*z) for x,y,z in hand(n).points)
            self.assertEqual(g.classify([replace(hand(n),points=p)])[0],n)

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


