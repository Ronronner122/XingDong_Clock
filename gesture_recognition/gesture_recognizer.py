"""醒动 A 模块。输入 OpenCV BGR 帧，左右均指使用者本人的手。"""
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
    # 近、远指间关节与指尖到腕部距离共同判定，半弯区间保留为未知。
    pip = angle(*p[i:i+3])
    dip = angle(*p[i+1:i+4])
    reach = dist(p[0], p[i+3]) / dist(p[0], p[i+1])
    if pip >= 155 and dip >= 150 and reach >= 1.15:
        return True
    if (pip <= 125 or dip <= 120) and reach <= 1.08:
        return False
    raise ValueError("ambiguous finger")


def value(hand):
    p = hand.points
    width = dist(p[5], p[17])
    if width < 20 or dist(p[5][:2], p[17][:2]) < .48 * width:
        raise ValueError("palm too small or sideways")
    for start in (1, 5, 9, 13, 17):
        chain = [p[0], *p[start:start+4]]
        for j, (a, b) in enumerate(zip(chain, chain[1:])):
            if not .055 * width < dist(a, b) < (2.2 if j == 0 else 1.25)*width:
                raise ValueError("invalid bone")
    # 收拢的拇指应靠近掌心。允许握拳时拇指横压其他手指。
    if dist(p[4], p[9]) > .85*width or dist(p[4], p[17]) > 1.12*width:
        raise ValueError("tuck thumb")
    bits = [finger(p, i) for i in (5, 9, 13, 17)]
    n = sum(bits)
    if bits != [True]*n + [False]*(4-n) or (hand.side == "Left" and n > 1):
        raise ValueError("unsupported fingers")
    return n * (5 if hand.side == "Left" else 1)


def classify(hands):
    if len(hands) != 2:
        return UNKNOWN, f"Detected {len(hands)}/2 hands"
    if {h.side for h in hands} != {"Left", "Right"}:
        return UNKNOWN, "Same label: face palms forward"
    boxes = []
    for h in hands:
        if not .70 <= h.score <= 1 or len(h.points) != 21:
            return UNKNOWN, "low confidence or missing points"
        if any(q is None or len(q) != 3 or not all(map(isfinite, q)) for q in h.points):
            return UNKNOWN, "bad landmark"
        x, y, _ = zip(*h.points)
        boxes.append((min(x), min(y), max(x), max(y)))
    # 用较小框面积归一化，覆盖一只小手时也能拒识。
    a, b = boxes
    area = min((r-l)*(d-t) for l,t,r,d in boxes)
    overlap = max(0, min(a[2], b[2])-max(a[0], b[0])) * max(
        0, min(a[3], b[3])-max(a[1], b[1]))
    if overlap >= .22*area:
        return UNKNOWN, "separate hands"
    try:
        total = 0
        for h in hands:
            total += value(h)
        return total, "ok"
    except (ValueError, ZeroDivisionError) as exc:
        return UNKNOWN, f"{h.side}: {exc}"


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


def decode(data, w, h, offset=0):
    landmarks = data.multi_hand_landmarks or []
    labels = data.multi_handedness or []
    if len(landmarks) != len(labels):
        return []
    hands = []
    for lm, label in zip(landmarks, labels):
        if not label.classification:
            return []
        c = label.classification[0]
        points = tuple((q.x*w+offset, q.y*h, q.z*w) for q in lm.landmark)
        hands.append(Hand(c.label, c.score, points))
    return hands


class GestureRecognizer:
    def __init__(self, required=5, *, static=False):
        import mediapipe as mp
        self.filter = Stability(required)
        self.hands = []
        self.rescue = None
        self.tick = 0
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
        self.tick = getattr(self, "tick", 0) + 1
        # 分区放大小手。静态模型不继承上一个区域的跟踪状态。
        # 仅接受中心落在各自半幅的结果，左右身份仍取自模型。
        if len(hands) < 2 and (hands or self.filter.count or self.tick % 3 == 0):
            if self.rescue is None:
                self.rescue = GestureRecognizer(static=True)
            candidates = []
            for right, (lo, hi) in enumerate(((0, 3*w//5), (2*w//5, w))):
                crop = rgb[:, lo:hi].copy()
                found = decode(self.rescue.model.process(crop), hi-lo, h, lo)
                valid = [a for a in found if len(a.points) == 21
                         and (a.points[9][0] >= w/2) == bool(right)
                         and all(lo <= x < hi for x, y, z in a.points)]
                if valid:
                    candidates.append(max(valid, key=lambda a: a.score))
            if len(candidates) == 2:
                hands = candidates
        self.hands = hands
        if any(not (0 <= x < w and 0 <= y < h)
               for a in hands for x, y, z in a.points):
            return self.filter.update(UNKNOWN, "Move hands away from edges")
        if len(hands) < len(data.multi_hand_landmarks or []):
            return self.filter.update(UNKNOWN, "Hand labels missing")
        return self.filter.update(*classify(hands))

    def close(self):
        try:
            if self.rescue is not None:
                self.rescue.close()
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
