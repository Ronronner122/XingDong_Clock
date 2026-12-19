"""独立回归测试，无需开启真实摄像头。"""
import json
import unittest
from unittest.mock import Mock, patch
import numpy as np

if __package__:
    from . import two_hand_challenge as ui
    from .challenge import Challenge, LOVE, TwoHandSession
    from .recognizer import ASSETS, IDS, ITEMS, Matcher, UNKNOWN, read_image
else:
    import two_hand_challenge as ui
    from challenge import Challenge, LOVE, TwoHandSession
    from recognizer import ASSETS, IDS, ITEMS, Matcher, UNKNOWN, read_image


class MatchingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bank=json.loads((ASSETS/"templates.json").read_text())
        cls.matcher=Matcher(cls.bank)

    def test_images(self):
        self.assertEqual(len(set(IDS)),12)
        self.assertEqual(set(IDS),set(self.bank))
        for item in ITEMS:
            self.assertGreater(read_image(item).size,0)

    def test_mirror_order_scale(self):
        for key in IDS:
            for sample in self.bank[key]:
                pair=np.array(sample)
                for order in (pair,pair[::-1]):
                    for sign in (-1,1):
                        transformed=order*[sign*.84,.84]+[1000,90]
                        self.assertEqual(self.matcher.classify(transformed).label,key)

    def test_invalid(self):
        pair=np.array(self.bank[IDS[0]][0])
        bad=pair.copy()
        bad[0,4]=np.nan
        for case in ([],pair[:1],pair[:,:20],bad,[pair[0],pair[0]],pair*.01):
            self.assertEqual(self.matcher.classify(case).label,UNKNOWN)

    def test_relaxed_variants(self):
        def make(kind):
            p=np.zeros((21,2))
            for i,x in enumerate((-.35,-.12,.12,.35)):
                a=5+4*i
                p[a:a+4]=[(x,-1),(x,-1.28),(x,-1.04),(x,-.86)]
            p[1:5]=[(-.22,-.42),(-.53,-.61),(-.55,-.86),(-.12,-.86)]
            if kind=="down":
                p[7:9]=[(-.48,-1.58),(-.61,-1.87)]
                p[11:13]=[(.04,-1.62),(.16,-1.91)]
                p=-p
            if kind=="pinch":
                p[7:9]=[(-.37,-1.51),(-.45,-1.49)]
                p[4]=(-.57,-1.46)
            if kind=="point":
                p[7:9]=[(-.35,-1.6),(-.35,-1.92)]
                p[4]=(-1.12,-.72)
                p=p@np.array([[0,1],[-1,0]])
            return p*70
        for a,b,label in (("down","down","inverted_v"),("pinch","pinch","finger_heart"),
                          ("point","fist",UNKNOWN),("fist","fist",UNKNOWN),
                          ("down","pinch",UNKNOWN)):
            pair=np.array([make(a)+[350,240],make(b)*[-1,1]+[225,265]])
            for data in (pair,pair[::-1]*[-1,1]+[640,0]):
                self.assertEqual(self.matcher.classify(data).label,label)

    def test_easy_08(self):
        left=np.zeros((21,2))
        for i,y in enumerate((-.35,-.12,.12,.35)):
            left[5+4*i:9+4*i]=[(1,y),(1.28,y),(1.04,y),(.86,y)]
        left[1:5]=[(.4,-.2),(.6,-.4),(.8,-.4),(.9,-.2)]
        left[7:9]=[(1.6,-.35),(1.9,-.35)]
        for gap in (0,.35,.60):
            pair=np.array([left,left*[-1,1]+[3.8+gap,0]])*70+[120,240]
            for data in (pair,pair[::-1],pair*[-1,1]+[640,0]):
                self.assertNotEqual(self.matcher.classify(data).label,"heart_finger")
        for shift in ([120,0],[0,90]):
            apart=pair.copy()
            apart[1]+=shift
            self.assertNotEqual(self.matcher.classify(apart).label,"heart_finger")

    def test_08_heart_outline(self):
        pair=np.array(self.bank["heart_finger"][0])
        pair=pair[np.argsort(pair[:,5,0])]
        for i,sign in enumerate((-1,1)):
            pair[i,[8,12],0]+=sign*9
            pair[i,8,1]-=8
        for data in (pair,pair[::-1],pair*[-1,1]+[640,0]):
            self.assertEqual(self.matcher.classify(data).label,"heart_finger")
        for tip in (8,12):
            open_shape=pair.copy()
            open_shape[0,tip,0]-=65
            self.assertNotEqual(self.matcher.classify(open_shape).label,"heart_finger")
        flat=pair.copy()
        flat[:,8,1]=flat[:,6,1]
        self.assertNotEqual(self.matcher.classify(flat).label,"heart_finger")

    def test_wrong_spacing(self):
        pair=np.array(self.bank[IDS[0]][0])
        pair[0]+=900
        self.assertEqual(self.matcher.classify(pair).label,UNKNOWN)

    def test_real_model_blank(self):
        session=TwoHandSession("love")
        try:
            blank=np.zeros((480,640,3),dtype=np.uint8)
            self.assertEqual(session.process(blank).recognized,UNKNOWN)
            self.assertEqual(ui.render(blank,session).shape,(640,1080,3))
        finally:
            session.close()


class GameTests(unittest.TestCase):
    def test_random(self):
        rng=Mock()
        rng.random.return_value=.09
        self.assertEqual(Challenge(rng=rng).progress.sequence,LOVE)
        rng.random.return_value=.10
        for key in IDS:
            rng.choice.return_value=key
            self.assertEqual(Challenge(rng=rng).progress.sequence,(key,))
            rng.choice.assert_called_with(IDS)

    def test_active_catalog(self):
        self.assertEqual(tuple(item["image"][:2] for item in ITEMS),
                         tuple(f"{i:02}" for i in range(1, 13)))
        self.assertEqual({item["image"] for item in ITEMS},
                         {photo.name for photo in ASSETS.glob("*.jpg")})
        for removed in ("stacked_hands", "finger_gun"):
            with self.assertRaises(ValueError):
                Challenge(removed)

    def test_every_target(self):
        for key in IDS:
            game=Challenge(key)
            for i in range(10):
                self.assertFalse(game.update(key,i/10).completed)
            self.assertTrue(game.update(key,1).completed)
            self.assertTrue(game.update(UNKNOWN,2).completed)

    def test_love(self):
        g=Challenge("love")
        for i,key in enumerate(LOVE):
            self.assertEqual(g.progress.target,key)
            for j in range(5):
                p=g.update(key,i*2+j*.2)
            self.assertEqual(p.index,i+1)
            self.assertEqual(g.update(UNKNOWN,i*2+.9).index,i+1)
        self.assertTrue(p.completed)
        self.assertIsNone(p.image_path)

    def test_reset(self):
        g=Challenge("love")
        for x in (0,.2,.4,.6):
            g.update(LOVE[0],x)
        self.assertEqual(g.update(LOVE[1],.7).hold,0)
        self.assertEqual(g.update(LOVE[0],.8).index,0)
        self.assertEqual(g.update(LOVE[0],4).hold,0)
        self.assertEqual(g.update(UNKNOWN,4.1).index,0)

    def test_brief_occlusion(self):
        for key in ("heart_finger","finger_heart","inverted_v"):
            game=Challenge(key)
            for i in range(7):
                p=game.update(key,i/10)
            self.assertEqual(p.hold,.6)
            for t in (.7,.8,.9):
                self.assertEqual(game.update(UNKNOWN,t).hold,.6)
            self.assertEqual(game.update(key,1).hold,.6)
            self.assertEqual(game.update(key,1.2).hold,.8)
            self.assertTrue(game.update(key,1.4).completed)

    def test_prolonged_loss(self):
        for bad in (UNKNOWN,"roof"):
            game=Challenge("finger_heart")
            for i in range(6):
                game.update("finger_heart",i/10)
            self.assertEqual(game.update(bad,.6).hold,.5)
            for i in range(7,13):
                p=game.update(bad,i/10)
            self.assertEqual(p.hold,0)
            self.assertFalse(p.completed)

    def test_no_progress_by_alternating(self):
        g=Challenge("inverted_v")
        for i in range(80):
            p=g.update("inverted_v" if i%2 else UNKNOWN,i/10)
            self.assertEqual(p.hold,0)

    def test_interrupt_near_finish(self):
        g=Challenge("inverted_v")
        for i in range(10):
            g.update("inverted_v",i/10)
        self.assertFalse(g.update("roof",1).completed)
        self.assertEqual(g.update("roof",1.3).hold,0)
        self.assertEqual(g.update("inverted_v",1.4).hold,0)

    def test_options(self):
        for args in (("bad",),("random",1.1),("random",-.1)):
            with self.assertRaises(ValueError):
                Challenge(*args)

    def test_camera(self):
        for state in ("open","read","quit","complete"):
            cv=Mock()
            cam=cv.VideoCapture.return_value
            cam.isOpened.return_value=state!="open"
            cam.read.return_value=(state!="read",Mock())
            cv.waitKey.return_value=113
            factory=Mock()
            factory.return_value.progress.completed=state=="complete"
            with patch.object(ui,"render"):
                if state in ("open","read"):
                    with self.assertRaises(RuntimeError):
                        ui.run_challenge(backend=cv,factory=factory)
                else:
                    self.assertEqual(ui.run_challenge(backend=cv,factory=factory),state=="complete")
            cam.release.assert_called_once()
            if state!="open":
                factory.return_value.close.assert_called_once()


if __name__=="__main__":
    unittest.main(verbosity=2)


