"""V3 双手识别。推理只使用关键点，坐标单位为像素。"""
import json
from pathlib import Path
from dataclasses import dataclass
import numpy as np

ASSETS = Path(__file__).resolve().parents[1] / "assets" / "two_hand_gesture"
ITEMS = json.loads((ASSETS / "gestures.json").read_text(encoding="utf8"))
NAMES = {item["id"]: item["name"] for item in ITEMS}
IDS = tuple(NAMES)
UNKNOWN = "UNKNOWN"
TIPS = [4, 8, 12, 16, 20]
FRAGILE = frozenset(("heart_finger", "inverted_v", "finger_heart", "finger_gun"))


def read_image(item):
    import cv2
    data = np.fromfile(ASSETS / item["image"], np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(item["image"])
    return image


class Detector:
    """追踪优先。紧贴的手可能被合为一只，按画面中线对两侧补检。"""
    def __init__(self, static=False):
        import mediapipe as mp
        self._factory = mp.solutions.hands.Hands
        self.main = self._factory(static_image_mode=static, max_num_hands=2,
                                  min_detection_confidence=.4, min_tracking_confidence=.5)
        self.extra = None
        self.split = 0

    def close(self):
        try:
            self.main.close()
        finally:
            if self.extra:
                self.extra.close()

    @staticmethod
    def _points(model, rgb, offset=0):
        h, w = rgb.shape[:2]
        data = model.process(np.ascontiguousarray(rgb))
        return [np.array([(q.x*w+offset, q.y*h) for q in hand.landmark])
                for hand in data.multi_hand_landmarks or [] if len(hand.landmark)==21]

    def detect(self, frame):
        import cv2
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h,w = rgb.shape[:2]
        hands = self._points(self.main, rgb)
        self.split = 0
        if len(hands) == 1:
            if self.extra is None:
                self.extra = self._factory(static_image_mode=True, max_num_hands=2,
                                           min_detection_confidence=.33)
            # V 字的两根食指常集中在同一半幅，窄区先找外侧手，宽区补中间的手。
            for k,(left,right) in enumerate(((.48,.62),(.62,.48),(.56,.56)),1):
                x=int(w*(1-right))
                a=[p for p in self._points(self.extra,rgb[:,:int(w*left)]) if p[9,0]<w*.5]
                b=[p for p in self._points(self.extra,rgb[:,x:],x) if p[9,0]>=w*.5]
                if a and b and features([a[0],b[0]]) is not None:
                    hands=[a[0],b[0]]
                    self.split=k
                    break
        if any(np.any(p<0) or np.any(p>=[w,h]) for p in hands):
            return []
        return hands


def features(hands):
    p=np.asarray(hands,dtype=float)
    if p.shape != (2,21,2) or not np.isfinite(p).all():
        return None
    center=p[:,[0,5,9,13,17]].mean(axis=1)
    lengths=np.linalg.norm(p[:,[5,9,13,17]]-p[:,0:1],axis=2)
    scale=lengths.mean(axis=1)
    if min(scale)<16 or min(scale)<.35*max(scale):
        return None
    delta=(center[1]-center[0])/scale.mean()
    if not .36 < np.linalg.norm(delta) < 6:
        return None
    shape=(p-center[:,None,:])/scale[:,None,None]
    if np.max(abs(shape))>4:
        return None
    # 比较所有跨手指尖距离，重点区分比心、圆圈和小屋顶。
    gaps=np.linalg.norm(p[0,TIPS,None,:]-p[1,None,TIPS,:].reshape(1,5,2),axis=-1)/scale.mean()
    return np.r_[shape.flatten(),delta,gaps.flatten()]


@dataclass(frozen=True)
class Match:
    label: str = UNKNOWN
    distance: float = float("inf")
    reason: str = "请让双手完整入镜，手势对准中线"


def small_heart(p):
    """08：两根食指弯出心顶凹口，中指斜向内收成心尖。距离按掌长归一化。"""
    scale = np.linalg.norm(p[:, [5,9,13,17]] - p[:, :1], axis=2).mean()
    left, right = sorted(p / scale, key=lambda hand: hand[5,0])
    top = (left[8] + right[8]) / 2
    bottom = (left[12] + right[12]) / 2
    # 两对指尖可有小缝，但需要在中间上下对齐，围出清晰的镂空。
    if not (.30 <= bottom[1]-top[1] <= 1.65 and abs(bottom[0]-top[0]) <= .39):
        return False
    for tip in (8,12):
        if np.linalg.norm(left[tip]-right[tip]) > .74:
            return False
    for hand, sign in ((left,1),(right,-1)):
        arch = min(hand[6,1],hand[7,1])
        if hand[8,1]-arch < .075 or sign*(hand[8,0]-hand[5,0]) < .22:
            return False
        if sign*(hand[12,0]-hand[9,0]) < .22 or hand[12,1]-hand[9,1] < .16:
            return False
        if sign*(hand[12,0]-hand[10,0]) < .09:
            return False
    return True


def relaxed_pose(hands):
    """按掌长归一化，避免手的大小、左右顺序和镜像影响简化动作。"""
    p = np.asarray(hands, dtype=float)
    lengths = np.linalg.norm(p[:, [5, 9, 13, 17]] - p[:, :1], axis=2).mean(axis=1)
    local = (p - p[:, :1]) / lengths[:, None, None]
    distance = np.linalg.norm
    if distance(p[0, 0]-p[1, 0]) < .50*lengths.mean():
        return UNKNOWN
    flags = []
    for hand in local:
        tips = hand[[8, 12, 16, 20]]
        bases = hand[[5, 9, 13, 17]]
        pip = hand[[6, 10, 14, 18]]
        reach = distance(tips, axis=1)
        extension = distance(tips-bases, axis=1)
        straight = (extension > .48) & (reach > distance(pip, axis=1)+.12)
        curled = (reach < 1.38) & ~straight
        index, middle = tips[:2]-bases[:2]
        # 10：手腕可分开，食指和中指朝下或斜向下，另两指自然收起。
        down = (straight[:2].all() and curled[2:].all()
                and min(index[1], middle[1]) > .18
                and (index[1]+middle[1]) > .68
                and distance(tips[0]-tips[1]) > .23)
        # 12：指尖轻触或略交叉。要求捏合点高于掌心，排除普通握拳。
        pinch = (distance(hand[4]-hand[8]) < .43 and curled[1:].all()
                 and max(hand[4,1], hand[8,1]) < -.84
                 and min(reach[0], distance(hand[4])) > 1.12
                 and reach[0] > reach[1:].mean()+.18)
        # 14：识别横伸的食指和竖起的拇指，允许中指伸直或收拢。
        point = (straight[0] and curled[2:].all() and abs(index[0]) > .44
                 and abs(index[1]) < 1.25*abs(index[0])
                 and hand[2,1]-hand[4,1] > .25 and distance(hand[4]-hand[8]) > .65)
        fist = curled.all() and distance(hand[4]-hand[9]) < 1.05
        flags.append((down, pinch, point, fist))
    if small_heart(p):
        return "heart_finger"
    if all(a[0] for a in flags):
        return "inverted_v"
    if all(a[1] for a in flags):
        return "finger_heart"
    for i,j in ((0,1),(1,0)):
        if flags[i][2] and flags[j][3]:
            support = p[j,[0,5,9,13,17]].mean(axis=0)
            if distance(support-p[i,0]) < 2.5*lengths.mean():
                return "finger_gun"
    return UNKNOWN


class Matcher:
    def __init__(self, templates=None):
        if templates is None:
            templates=json.loads((ASSETS/"templates.json").read_text(encoding="utf8"))
        self.labels=[]
        vectors=[]
        for key in IDS:
            for hand_pair in templates[key]:
                p=np.array(hand_pair,dtype=float)
                # 不依赖 MediaPipe 返回顺序或左右标签，允许整体镜像。
                for sign in (1,-1):
                    for pair in (p,p[::-1]):
                        v=features(pair*[sign,1])
                        if v is None:
                            raise ValueError(key)
                        vectors.append(v)
                        self.labels.append(key)
        self.bank=np.array(vectors)
        self.labels=np.asarray(self.labels)

    def classify(self,hands):
        v=features(hands)
        if v is None:
            return Match()
        initial = self._score(v)
        # 模板通道也要求心形，防止仅靠两个食指相对通过。
        if initial.label == "heart_finger" and not small_heart(np.asarray(hands)):
            return Match(UNKNOWN,initial.distance,"食指微弯，中指向下围出心尖")
        # 高相似度原图优先。其余情况独立判定简化动作，不读取本轮答案。
        if initial.label == UNKNOWN or initial.distance > .40:
            relaxed = relaxed_pose(hands)
            if relaxed != UNKNOWN:
                return Match(relaxed, reason="简化动作已识别")
        if initial.label != UNKNOWN or initial.distance > 1.4:
            return initial
        # 仅在原判定拒识时尝试补偿小角度倾斜。仍与整个库竞争，不能用目标提示猜答案。
        candidates = []
        for degrees in (-15, 15):
            theta = np.deg2rad(degrees)
            c, s = np.cos(theta), np.sin(theta)
            rotated = v.copy()
            rotated[:86] = (v[:86].reshape(-1,2) @ [[c,-s],[s,c]]).ravel()
            match = self._score(rotated)
            if match.label != UNKNOWN:
                candidates.append(match)
        if candidates and len({m.label for m in candidates}) == 1:
            best = min(candidates, key=lambda m: m.distance)
            if best.label in FRAGILE and best.label != "heart_finger" and best.distance < initial.distance - .035:
                return best
        return initial

    def _score(self,v):
        diff=self.bank-v
        shape=np.linalg.norm(diff[:,:84].reshape(-1,2,21,2),axis=-1)
        pose=shape.mean(axis=(1,2))+.55*shape[:,:,TIPS].mean(axis=(1,2))
        separation=np.linalg.norm(diff[:,84:86],axis=1)
        contacts=np.abs(diff[:,86:]).mean(axis=1)
        score=pose+.19*separation+.16*contacts
        best=score.argmin()
        label=self.labels[best]
        value=float(score[best])
        margin=score[self.labels!=label].min()-value
        if value>.72 or margin<.04 or separation[best]>1.25:
            return Match(UNKNOWN,value,"请调整指尖、手掌角度和双手间距")
        return Match(str(label),value,"已识别")


