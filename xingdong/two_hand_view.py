"""双手图例与操作提示。只保留当前照片的缩略图。"""

import tkinter as tk

from PIL import Image, ImageTk


TIPS = {
    "heart_finger": "食指微弯，中指向下围出心尖，指尖可留小缝。",
    "inverted_v": "双手各比一个剪刀手，斜向下，两手可以分开。",
    "finger_heart": "两手各捏合拇指和食指，指尖朝上，不必交叉。",
}


def tip_for(key):
    return TIPS.get(key, "双手放在画面中央，露出手腕，照图保持稳定。")


class ReferencePhoto(tk.Canvas):
    def __init__(self, parent, bg):
        super().__init__(parent, width=1, height=1, bg=bg, highlightthickness=0)
        self.source = self.photo = None
        self.bind("<Configure>", self._draw)

    def show(self, path):
        self.delete("all")
        self.source = self.photo = None
        if path:
            with Image.open(path) as image:
                image.draft("RGB", (700, 520))
                image.thumbnail((700, 520), Image.Resampling.LANCZOS)
                self.source = image.copy()
            self._draw()

    def _draw(self, event=None):
        w, h = self.winfo_width(), self.winfo_height()
        if self.source is None or min(w, h) < 2:
            return
        image = self.source.copy()
        image.thumbnail((w, h), Image.Resampling.LANCZOS)
        self.photo = ImageTk.PhotoImage(image, master=self)
        self.delete("all")
        self.create_image(w // 2, h // 2, image=self.photo)
