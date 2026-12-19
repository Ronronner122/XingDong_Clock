"""双手预览共用的骨骼绘制，只使用当前帧的像素坐标。"""

import cv2
import numpy as np


# OpenCV 使用 BGR。按画面中的手腕位置排序，避免检测返回顺序变化时跳色。
RED = (54, 57, 242)
GREEN = (82, 197, 14)
PATHS = (
    (0, 1, 2, 3, 4), (5, 6, 7, 8), (9, 10, 11, 12),
    (13, 14, 15, 16), (17, 18, 19, 20), (0, 5, 9, 13, 17, 0),
)


def draw_hands(view, hands):
    """在显示帧上绘制关节点和连线，缺失或无效的手不绘制。"""
    valid = [hand for hand in hands if np.shape(hand) == (21, 2) and np.isfinite(hand).all()]
    if not valid:
        return
    height, width = view.shape[:2]
    thickness = max(2, round(max(width, height) / 275))
    valid.sort(key=lambda hand: hand[0][0])
    for i, hand in enumerate(valid[:2]):
        left = i == 0 if len(valid) > 1 else hand[0][0] < width / 2
        color = RED if left else GREEN
        pts = np.rint(hand).astype(np.int32)
        paths = [pts[list(path)] for path in PATHS]
        cv2.polylines(view, paths, False, color, thickness, cv2.LINE_AA)
        for point in pts:
            cv2.circle(view, tuple(point), thickness + 1, color, -1, cv2.LINE_AA)
            cv2.circle(view, tuple(point), thickness, (255, 255, 255), -1, cv2.LINE_AA)
