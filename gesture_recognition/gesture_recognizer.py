"""醒动 A 模块单手数字识别。输入 OpenCV BGR 帧，左右均指使用者本人的手。"""
from dataclasses import dataclass
from math import acos, degrees, dist, hypot, isfinite

UNKNOWN = "UNKNOWN"
Digit = int | str


@dataclass(frozen=True)
class Hand:
    side: str
    score: float
    points: tuple  # 21 个 (x,y,z)，三个轴统一使用像素尺度


@dataclass(frozen=True)
class Result:
    raw: Digit
    stable: Digit
    frames: int
    reason: str


def angle(a, b, c):
    u = [i-j for i, j in zip(a, b)]
    v = [i-j for i, j in zip(c, b)]
    length = hypot(*u) * hypot(*v)
    if length < 1e-6:
        raise ValueError("degenerate joint")
    cosine = sum(i*j for i, j in zip(u, v)) / length
    return degrees(acos(max(-1, min(1, cosine))))


def finger(p, i):
    # 结合指间关节角度和指尖相对手腕的距离，半伸状态保留为未知。
    pip = angle(*p[i:i+3])
    dip = angle(*p[i+1:i+4])
    reach = dist(p[0], p[i+3]) / dist(p[0], p[i+1])
    if pip >= 150 and dip >= 140 and reach > 1.12:
        return "up"
    if reach <= 1.10 and (pip < 138 or dip < 125):
        return "down"
    return "?"


def classify(hands):
    """单手数字。左右手使用相同的角度、距离和手掌局部坐标规则。"""
    if len(hands) != 1:
        return UNKNOWN, "Show one hand" if not hands else "Only one hand please"
    p = hands[0].points
    if len(p) != 21 or any(q is None or len(q) != 3 or not all(map(isfinite,q)) for q in p):
        return UNKNOWN, "Invalid landmarks"
    width = dist(p[5], p[17])
    palm = dist(p[0], p[9])
    if width < 18 or palm < 24 or not .28 < width/palm < 1.65:
        return UNKNOWN, "Show full palm closer"
    for start in (1, 5, 9, 13, 17):
        chain = [p[0], *p[start:start+4]]
        for a,b in zip(chain, chain[1:]):
            if not .035*palm < dist(a,b) < 1.8*palm:
                return UNKNOWN, "Check finger visibility"
    if any(dist(p[0],p[i]) < .2*palm for i in (6,10,14,18)):
        return UNKNOWN, "Check knuckles"

    # 7 的三指尖聚在掌外，指尖到腕部的距离可排除握拳时拇指压住食指。
    cluster = max(dist(p[a],p[b]) for a,b in ((4,8),(4,12),(8,12)))
    if (cluster < .42*palm and min(dist(p[0],p[i]) for i in (4,8,12)) > 1.04*palm
            and all(finger(p,i) != "up" for i in (13,17))
            and angle(p[5],p[6],p[7]) > 95 and angle(p[9],p[10],p[11]) > 95):
        return 7, "ok"

    # 将拇指投影到小指根指向食指根的轴上，镜像或旋转不改变结果。
    spread = sum((a-b)*(b-c) for a,b,c in zip(p[4],p[5],p[17])) / width**2
    if spread > .22 and dist(p[4],p[17]) > 1.25*width and angle(p[2],p[3],p[4]) > 135:
        thumb = True
    elif spread < .16 or dist(p[4],p[17]) < 1.15*width:
        thumb = False
    else:
        return UNKNOWN, "Open or tuck thumb"

    states = [finger(p,i) for i in (5,9,13,17)]
    if states[1:] == ["down"]*3 and states[0] != "up" and not thumb:
        # 9 的食指近关节高出其余弯曲手指，指尖仍在掌外；0 的指尖收回掌内。
        bend = angle(p[5],p[6],p[7])
        tip = sum((a-b)*(c-b) for a,b,c in zip(p[8],p[0],p[9])) / palm**2
        raised = (dist(p[6],p[0])-dist(p[10],p[0]))/palm
        if bend < 130 and tip > 1.10 and (raised > .07 or tip > 1.27):
            return 9, "ok"
        if states[0] == "down" and tip < 1.08:
            return 0, "ok"
        return UNKNOWN, "Curl index higher for 9"
    if "?" in states:
        return UNKNOWN, "Straighten or curl fingers"
    # 从拇指到小指依次编码。
    bits = (thumb, *(state == "up" for state in states))
    codes = {(0,1,0,0,0):1, (0,1,1,0,0):2, (0,1,1,1,0):3,
             (0,1,1,1,1):4, (1,1,1,1,1):5, (1,0,0,0,1):6, (1,1,0,0,0):8}
    if bits in codes:
        return codes[bits], "ok"
    return UNKNOWN, "Thumb to pinky: " + "".join(str(int(b)) for b in bits)


class Stability:
    def __init__(self, required=5):
        if required < 2:
            raise ValueError("need at least two frames")
        self.required = required
        self.last = UNKNOWN
        self.count = 0

    def update(self, raw, reason="ok"):
        self.count = 0 if raw == UNKNOWN else (self.count+1 if raw == self.last else 1)
        self.last = raw
        stable = raw if self.count >= self.required else UNKNOWN
        return Result(raw, stable, self.count, reason)


def decode(data, w, h):
    landmarks = data.multi_hand_landmarks or []
    labels = data.multi_handedness or []
    if len(landmarks) != len(labels):
        return []
    hands = []
    for lm, label in zip(landmarks, labels):
        if not label.classification:
            return []
        c = label.classification[0]
        points = tuple((q.x*w, q.y*h, q.z*w) for q in lm.landmark)
        hands.append(Hand(c.label, c.score, points))
    return hands


class GestureRecognizer:
    def __init__(self, required=5, *, static=False):
        import mediapipe as mp
        self.filter = Stability(required)
        self.hands = []
        options = dict(max_num_hands=2, min_detection_confidence=.5,
                       min_tracking_confidence=.5, static_image_mode=static)
        self._resources = None
        try:
            self.model = mp.solutions.hands.Hands(**options)
        except FileNotFoundError:
            from pathlib import Path
            from tempfile import TemporaryDirectory
            from shutil import copy2
            from mediapipe.python import solution_base

            source = Path(mp.__file__).parent / "modules"
            graph = source / "hand_landmark/hand_landmark_tracking_cpu.binarypb"
            if str(source).isascii() or not graph.is_file():
                raise
            # Windows 下部分版本无法打开中文路径。仅临时复制 Hands 所需资源。
            self._resources = TemporaryDirectory(prefix="xingdong_")
            root = Path(self._resources.name)
            original = solution_base.__file__
            try:
                if not str(root).isascii():
                    raise RuntimeError("请将 TEMP 设置为纯英文路径后重试")
                for item in (graph, source / "hand_landmark/hand_landmark_full.tflite",
                             source / "hand_landmark/handedness.txt",
                             source / "palm_detection/palm_detection_full.tflite"):
                    target = root / "mediapipe/modules" / item.relative_to(source)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    copy2(item, target)
                # SolutionBase 根据自身文件位置推导资源根目录，仅在初始化期间切换。
                solution_base.__file__ = str(root / "mediapipe/python/solution_base.py")
                self.model = mp.solutions.hands.Hands(**options)
            except Exception:
                self._resources.cleanup()
                raise
            finally:
                solution_base.__file__ = original

    def process(self, frame, *, mirrored=False):
        import cv2
        # Hands 按自拍镜像图标注解剖左右手。已镜像的输入无需再翻转。
        view = frame if mirrored else cv2.flip(frame, 1)
        h, w = view.shape[:2]
        rgb = cv2.cvtColor(view, cv2.COLOR_BGR2RGB)
        data = self.model.process(rgb)
        hands = decode(data, w, h)
        self.hands = hands
        if any(not (0 <= x < w and 0 <= y < h)
               for a in hands for x, y, z in a.points):
            return self.filter.update(UNKNOWN, "Move hands away from edges")
        if len(hands) < len(data.multi_hand_landmarks or []):
            return self.filter.update(UNKNOWN, "Hand labels missing")
        return self.filter.update(*classify(hands))

    def close(self):
        try:
            self.model.close()
        finally:
            if self._resources is not None:
                self._resources.cleanup()


def preview(index=0, mirrored=False, *, backend=None, factory=GestureRecognizer, limit=None):
    if backend is None:
        import cv2 as backend
    cv = backend
    camera = cv.VideoCapture(index)
    try:
        if not camera.isOpened():
            raise RuntimeError("摄像头启动失败，请检查权限、占用或设备编号")
        recognizer = factory()
        try:
            count = 0
            while limit is None or count < limit:
                ok, frame = camera.read()
                if not ok or frame is None:
                    raise RuntimeError("摄像头读取失败")
                view = frame.copy() if mirrored else cv.flip(frame, 1)
                result = recognizer.process(view, mirrored=True)
                count += 1
                for hand in recognizer.hands:
                    if len(hand.points) != 21 or not all(isfinite(v) for p in hand.points for v in p):
                        continue
                    pts = [(int(x), int(y)) for x,y,z in hand.points]
                    color = (70,225,255) if hand.side == "Left" else (255,190,80)
                    for start in (1,5,9,13,17):
                        prev = 0
                        for j in range(start,start+4):
                            cv.line(view, pts[prev], pts[j], color, 2)
                            prev = j
                    for pt in pts:
                        cv.circle(view, pt, 3, (255,255,255), -1)
                    x,y = pts[0]
                    cv.putText(view, f"{hand.side} {hand.score:.0%}",
                               (max(0,min(x-50,view.shape[1]-130)),min(y+20,view.shape[0]-8)),
                               cv.FONT_HERSHEY_SIMPLEX,.6,color,2,cv.LINE_AA)
                lines = [f"Digit: {result.stable}", f"Raw: {result.raw}   Frames: {result.frames}",
                         result.reason, "Q / Esc: exit"]
                for i, line in enumerate(lines):
                    for color, thickness in [((0,0,0), 4), ((90,255,180), 2)]:
                        cv.putText(view, line, (12, 34+i*32), cv.FONT_HERSHEY_SIMPLEX,
                                   .72, color, thickness, cv.LINE_AA)
                cv.imshow("XingDong", view)
                if cv.waitKey(1) & 255 in (27, 81, 113) or cv.getWindowProperty(
                        "XingDong", cv.WND_PROP_VISIBLE) < 1:
                    break
            return count
        finally:
            recognizer.close()
    finally:
        camera.release()
        cv.destroyAllWindows()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--mirrored", action="store_true", help="驱动已镜像时使用")
    args = parser.parse_args()
    preview(args.camera, args.mirrored)


