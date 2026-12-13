"""醒动 A 模块：单手六位挑战。直接运行本文件即可，不启动闹钟。"""
from dataclasses import dataclass
from secrets import randbelow
from functools import lru_cache
from time import monotonic

if __package__:
    from .gesture_recognizer import GestureRecognizer, Result, UNKNOWN
else:
    from gesture_recognizer import GestureRecognizer, Result, UNKNOWN


@dataclass(frozen=True)
class Progress:
    digits: tuple[int, ...]
    index: int
    waiting_release: bool

    @property
    def completed(self):
        return self.index == len(self.digits)

    @property
    def target(self):
        return None if self.completed else self.digits[self.index]


class GestureChallenge:
    """每轮创建一个实例。每帧传入识别结果，读取返回值的 completed 属性。"""

    def __init__(self, digits=None):
        values = tuple(randbelow(10) for _ in range(6)) if digits is None else tuple(digits)
        if len(values) != 6 or any(type(x) is not int or not 0 <= x <= 9 for x in values):
            raise ValueError("必须提供六个 0 到 9 的整数")
        self.progress = Progress(values, 0, False)
        self._absent = 0

    def update(self, result: Result, *, no_hand=False) -> Progress:
        p = self.progress
        if p.completed:
            return p
        digit = result.stable
        if p.waiting_release:
            # 只在相邻数字相同时要求松手。短暂误识别、半弯、遮挡均无法直接解锁。
            self._absent = self._absent + 1 if no_hand and result.raw == UNKNOWN else 0
            changed = not no_hand and digit != UNKNOWN and digit != p.target
            if self._absent >= 5 or changed:
                self.progress = Progress(p.digits, p.index, False)
                self._absent = 0
        elif not no_hand and digit == p.target:
            i = p.index + 1
            repeat = i < len(p.digits) and p.digits[i] == digit
            self.progress = Progress(p.digits, i, repeat)
        return self.progress


@lru_cache(maxsize=4)
def font(size):
    from PIL import ImageFont
    return ImageFont.truetype("msyh.ttc", size)


def render(view, hands, result, progress):
    """在摄像头画面上方绘制进度，避免提示文字遮挡手指。"""
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw

    for hand in hands:
        if len(hand.points) != 21 or not np.isfinite(hand.points).all():
            continue
        pts = np.array(hand.points)[:, :2].astype(np.int32)
        for i in (1, 5, 9, 13, 17):
            cv2.polylines(view, [pts[[0, i, i+1, i+2, i+3]]], False, (110,230,150), 2)
        for pt in pts:
            cv2.circle(view, tuple(pt), 3, (255,255,255), -1)
    width = 720
    view = cv2.resize(view, (width, round(view.shape[0]*width/view.shape[1])))
    panel = Image.new("RGB", (width, 186), "#111c30")
    draw = ImageDraw.Draw(panel)
    draw.text((22, 10), f"醒动   /   单手数字挑战      {progress.index} / 6", "#f2f7ff", font(21))
    draw.text((540, 15), "Q / Esc   退出挑战", "#bdcde4", font(16))
    for i, n in enumerate(progress.digits):
        x = 22 + 115*i
        done, active = i < progress.index, i == progress.index
        bg = "#15594e" if done else "#ffcd68" if active else "#263651"
        draw.rounded_rectangle((x, 49, x+100, 111), radius=10, fill=bg)
        draw.text((x+50, 78), str(n), "#111c30" if active else "white", font(36), anchor="mm")
    if progress.completed:
        hint = "挑战完成！六位数字全部正确"
    elif progress.waiting_release:
        hint = "数字重复，请先移开手或换个手势，再比一次"
    elif result.stable != UNKNOWN:
        hint = f"请比出 {progress.target}，已完成的进度会保留"
    else:
        hint = f"请比出 {progress.target}，保持手势稳定" if hands else "请将一只手放入画面"
    draw.text((22, 118), hint, "#94efcf", font(20))
    draw.text((22, 152), f"稳定识别  {result.stable}      当前帧  {result.raw}      {result.reason}",
              "#c5d3e8", font(16))
    return np.vstack((cv2.cvtColor(np.asarray(panel), cv2.COLOR_RGB2BGR), view))


def run_challenge(camera_index=0, mirrored=False, *, backend=None, factory=GestureRecognizer):
    """完成返回 True，手动退出返回 False，设备故障抛出 RuntimeError。"""
    if backend is None:
        import cv2 as backend
    cv = backend
    game = GestureChallenge()
    title = "XingDong - Gesture Challenge"
    camera = cv.VideoCapture(camera_index)
    try:
        if not camera.isOpened():
            raise RuntimeError("摄像头打开失败，请检查占用和设备编号")
        recognizer = factory()
        try:
            while True:
                ok, frame = camera.read()
                if not ok or frame is None:
                    raise RuntimeError("摄像头读取失败")
                view = frame if mirrored else cv.flip(frame, 1)
                result = recognizer.process(view, mirrored=True)
                p = game.update(result, no_hand=not recognizer.hands)
                cv.imshow(title, render(view, recognizer.hands, result, p))
                if p.completed:
                    deadline = monotonic() + 1.5
                    while monotonic() < deadline:
                        if cv.waitKey(30) >= 0 or cv.getWindowProperty(title, cv.WND_PROP_VISIBLE) < 1:
                            break
                    return True
                if cv.waitKey(1) & 255 in (27, 81, 113) or cv.getWindowProperty(
                        title, cv.WND_PROP_VISIBLE) < 1:
                    return False
        finally:
            recognizer.close()
    finally:
        camera.release()
        cv.destroyAllWindows()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--mirrored", action="store_true")
    args = parser.parse_args()
    print("挑战完成" if run_challenge(args.camera, args.mirrored) else "已退出，挑战未完成")
