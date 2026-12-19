"""挑战逻辑与摄像头、Tkinter 互相独立。"""
from dataclasses import dataclass
from time import monotonic
import random
if __package__:
    from .recognizer import IDS, ITEMS, ASSETS, UNKNOWN, Detector, Matcher, FRAGILE
else:
    from recognizer import IDS, ITEMS, ASSETS, UNKNOWN, Detector, Matcher, FRAGILE

LOVE = ("letter_l","letter_o","letter_v","letter_e")
IMAGES = {item["id"]: ASSETS/item["image"] for item in ITEMS}


@dataclass(frozen=True)
class Progress:
    sequence: tuple
    index: int
    hold: float
    recognized: str

    @property
    def completed(self):
        return self.index == len(self.sequence)

    @property
    def target(self):
        return None if self.completed else self.sequence[self.index]

    @property
    def image_path(self):
        return IMAGES.get(self.target)


class Challenge:
    """每轮只抽取一次。mode 支持 random、love 或任意手势 id。"""
    def __init__(self, mode="random", love_probability=.10, rng=None):
        if not 0 <= love_probability <= 1:
            raise ValueError("隐藏款概率应在 0 和 1 之间")
        rng=rng or random.SystemRandom()
        if mode=="random":
            mode="love" if rng.random()<love_probability else rng.choice(IDS)
        if mode!="love" and mode not in IDS:
            raise ValueError("未知挑战模式")
        self.duration=.8 if mode=="love" else 1.0
        self.progress=Progress(LOVE if mode=="love" else (mode,),0,0,UNKNOWN)
        self.last = None
        self._reset_hold()

    def _reset_hold(self):
        self.elapsed = 0.
        self.frames = 0
        self.missing_since = None
        self.wrong_since = None

    def update(self, label, now=None):
        p = self.progress
        if p.completed:
            return p
        now = monotonic() if now is None else now
        dt = 0. if self.last is None else now - self.last
        self.last = now
        if not 0 <= dt <= .45:
            self._reset_hold()
        # 部分动作容易被遮挡。暂时保留进度，但不把丢失时间算成命中。
        tolerant = p.target in FRAGILE
        if self.missing_since is not None and now-self.missing_since > .45:
            self._reset_hold()
        if self.wrong_since is not None and now-self.wrong_since > .20:
            self._reset_hold()
        index = p.index
        if label != p.target:
            if not tolerant:
                self._reset_hold()
            elif self.frames:
                if self.missing_since is None:
                    self.missing_since = now
                if label != UNKNOWN and self.wrong_since is None:
                    self.wrong_since = now
        else:
            if self.frames and self.missing_since is None:
                self.elapsed += dt
            self.missing_since = self.wrong_since = None
            self.frames += 1
        hold = min(1., round(self.elapsed/self.duration, 8), self.frames/4)
        if label == p.target and hold >= 1:
            index += 1
            self._reset_hold()
            hold = 1. if index == len(p.sequence) else 0.
        self.progress = Progress(p.sequence, index, hold, label)
        return self.progress


class TwoHandSession:
    """B 可在后台逐帧调用 process，调用方拥有摄像头。"""
    def __init__(self, mode="random", love_probability=.1):
        self.game=Challenge(mode,love_probability)
        self.matcher=Matcher()
        self.detector=Detector(static=True)
        self.hands=[]
        self.match=self.matcher.classify([])

    @property
    def progress(self):
        return self.game.progress

    def process(self, frame):
        if self.progress.completed:
            return self.progress
        self.hands=self.detector.detect(frame)
        self.match=self.matcher.classify(self.hands)
        # 重叠手势对画面边距敏感，按中心局部重新检测并还原坐标。
        if self.match.label==UNKNOWN and len(self.hands)==1:
            h,w=frame.shape[:2]
            x,y=(w-1)//20,round(h*.05)
            if x and y:
                rgb=frame[y:h-y,x:w-x,::-1]
                pair=[p+[x,y] for p in self.detector._points(self.detector.main,rgb)]
                if len(pair)==2 and all((p>=0).all() and (p<[w,h]).all() for p in pair):
                    self.hands=pair
                    self.match=self.matcher.classify(pair)
        return self.game.update(self.match.label)

    def close(self):
        self.detector.close()




