"""直接运行即可测试挑战，不打开真实摄像头。"""
import unittest
from unittest.mock import Mock, patch

if __package__:
    from . import gesture_challenge as g
    from .gesture_recognizer import Stability
else:
    import gesture_challenge as g
    from gesture_recognizer import Stability


def stable(n):
    return g.Result(n, n, 5, "ok")


class ChallengeTests(unittest.TestCase):
    def test_random_and_zero(self):
        with patch.object(g, "randbelow", side_effect=[0,9,9,1,0,8]) as random:
            p = g.GestureChallenge().progress
            self.assertEqual(p.digits, (0,9,9,1,0,8))
            self.assertEqual(p.target, 0)
            self.assertEqual([c.args for c in random.call_args_list], [(10,)]*6)

    def test_invalid(self):
        for seq in ([], range(7), [1]*5+[10], [False]*6, [-1]*6):
            with self.assertRaises(ValueError):
                g.GestureChallenge(seq)

    def test_order_and_latched_completion(self):
        game = g.GestureChallenge(range(6))
        for i in range(6):
            self.assertEqual(game.update(stable(9)).index, i)
            p = game.update(stable(i))
            self.assertEqual(p.completed, i == 5)
        self.assertIsNone(p.target)
        self.assertEqual(game.update(stable(0)), p)

    def test_stability(self):
        game = g.GestureChallenge(range(6))
        f = Stability()
        for n in [0]*4+[g.UNKNOWN]+[0]*4:
            self.assertEqual(game.update(f.update(n)).index, 0)
        self.assertEqual(game.update(f.update(0)).index, 1)

    def test_repeat(self):
        game = g.GestureChallenge([7]*6)
        for i in range(1,7):
            for _ in range(40):
                self.assertEqual(game.update(stable(7)).index, i)
            self.assertEqual(game.update(stable(8)).index, i)
        self.assertTrue(game.progress.completed)

    def test_release(self):
        game = g.GestureChallenge([0,0,1,2,3,4])
        game.update(stable(0))
        missing = g.Result(g.UNKNOWN,g.UNKNOWN,0,"lost")
        for _ in range(4):
            game.update(missing,no_hand=True)
        for _ in range(10):
            game.update(missing)
        self.assertTrue(game.update(stable(0)).waiting_release)
        for _ in range(5):
            game.update(missing,no_hand=True)
        self.assertEqual(game.update(stable(0)).index,2)

    def test_camera_loop(self):
        for mode in ("complete","quit","open_error","read_error"):
            with self.subTest(mode=mode), patch.object(g,"randbelow",side_effect=range(6)), patch.object(g,"render"):
                cv, factory = Mock(), Mock()
                cam = cv.VideoCapture.return_value
                cam.isOpened.return_value = mode != "open_error"
                cam.read.return_value = (mode != "read_error", Mock())
                factory.return_value.process.side_effect = [stable(i) for i in range(6)]
                cv.waitKey.side_effect = [113] if mode=="quit" else [-1]*5+[13]
                cv.getWindowProperty.return_value = 1
                if mode.endswith("error"):
                    with self.assertRaises(RuntimeError):
                        g.run_challenge(backend=cv,factory=factory)
                else:
                    self.assertEqual(g.run_challenge(backend=cv,factory=factory), mode=="complete")
                cam.release.assert_called_once()
                cv.destroyAllWindows.assert_called_once()
                if mode != "open_error":
                    factory.return_value.close.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
