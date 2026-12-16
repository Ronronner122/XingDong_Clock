"""每轮生成任务，只读取识别器的结果，不接触摄像头或关键点。"""

from dataclasses import dataclass
import json
from pathlib import Path
import random

MANIFEST = Path(__file__).resolve().parents[1] / "assets" / "gestures" / "gestures.json"
SEQUENCE_LENGTH = 6
LABELS = {digit: f"digit_{digit}" for digit in range(10)}


HAND_NAMES = (
    "握拳", "伸出食指", "食指和中指伸直", "食指、中指和无名指伸直",
    "收起拇指，伸出其余四指", "五指张开", "伸出拇指和小指", "拇指、食指和中指指尖捏拢",
    "伸出拇指和食指", "食指弯成钩，其余收拢",
)


def make_sequence():
    return tuple(random.randrange(10) for _ in range(SEQUENCE_LENGTH))


def hand_hint(digit):
    return HAND_NAMES[digit]


@dataclass(frozen=True)
class GestureCard:
    name: str
    label: str
    image: Path


def load_cards(manifest=MANIFEST):
    from PIL import Image

    manifest = Path(manifest)
    try:
        data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ValueError("无法读取手势清单，请检查 assets/gestures/gestures.json。") from exc
    if not isinstance(data, list) or not data:
        raise ValueError("手势图片库为空或格式错误。")
    cards = []
    fields = ("id", "name", "label", "image")
    used = {key: set() for key in fields}
    for i, row in enumerate(data, 1):
        if not isinstance(row, dict):
            raise ValueError(f"手势清单第 {i} 项格式错误。")
        for key in fields:
            value = row.get(key)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"手势清单第 {i} 项缺少 {key}。")
            if value.casefold() in used[key]:
                raise ValueError(f"手势清单第 {i} 项 {key} 重复。")
            used[key].add(value.casefold())
        if row["label"] not in LABELS.values():
            raise ValueError(f"手势清单第 {i} 项使用了不支持的标签。")
        path = manifest.parent / row["image"]
        if path.name != row["image"] or path.resolve().parent != manifest.parent.resolve():
            raise ValueError(f"手势清单第 {i} 项图片路径无效。")
        try:
            with Image.open(path) as picture:
                picture.load()
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise ValueError(f"手势图片丢失或损坏，请检查 {path.name}。") from exc
        number = int(row["label"].split("_")[-1])
        if path.name != row["label"] + ".png" or row["name"] != HAND_NAMES[number]:
            raise ValueError(f"手势清单第 {i} 项的标签、名称和图片不匹配。")
        cards.append(GestureCard(row["name"], row["label"], path))
    return cards


def pick_card(manifest=MANIFEST):
    return random.choice(load_cards(manifest))


class GestureTask:
    """处理连续重复数字的移手要求，并将稳定数字映射到图片。"""

    def __init__(self, sequence=None, card=None):
        from gesture_recognition.gesture_challenge import GestureChallenge

        self.card = card
        self.game = None
        if card is None:
            self.game = GestureChallenge(make_sequence() if sequence is None else sequence)
        self.sequence = self.game.progress.digits if self.game else ()
        self.target = SEQUENCE_LENGTH if self.game else 1
        self.current_index = 0
        self.feedback = ""
        self.seen = None

    @property
    def complete(self):
        return self.current_index == self.target

    @property
    def need_release(self):
        return bool(self.game and self.game.progress.waiting_release)

    @property
    def prompt(self):
        if self.complete:
            return "挑战完成"
        if self.need_release:
            return "请先移开手，再比一次"
        if self.card:
            return self.card.name
        return f"请做数字 {self.game.progress.target}"

    def consume(self, result, no_hand=False):
        """每个相机帧只出队一次。UNKNOWN 不匹配任何图片，包括数字 0。"""
        from gesture_recognition.gesture_recognizer import UNKNOWN, Result

        if self.complete:
            return
        digit = result.stable
        self.seen = digit if type(digit) is int and digit in LABELS else None
        self.feedback = ""
        if self.need_release:
            # 相邻目标相同时，必须先移开手。改比其他数字不会复位。
            neutral = Result(UNKNOWN, UNKNOWN, 0, "release")
            self.game.update(neutral, no_hand=no_hand and result.raw == UNKNOWN)
            return
        if no_hand:
            self.feedback = "请将一只手放入画面"
            return
        if self.seen is None:
            self.feedback = {
                "Only one hand please": "只保留一只手",
                "Move hands away from edges": "请将手移到画面中央",
                "Show full palm closer": "请靠近镜头，露出完整手掌",
            }.get(result.reason, "保持手势，等待识别")
            return
        if self.card:
            if LABELS[digit] == self.card.label:
                self.current_index = 1
            else:
                self.feedback = f"识别到 {digit}，请对照图片"
        else:
            old = self.current_index
            self.current_index = self.game.update(result).index
            if old == self.current_index:
                self.feedback = f"识别到 {digit}，请再试一次"
