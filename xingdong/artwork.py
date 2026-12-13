"""醒动自带的海报字体和本地插画。"""

from functools import lru_cache
from math import cos, pi, sin
from pathlib import Path
import tkinter as tk


ASSETS = Path(__file__).resolve().parent.parent / "assets"


@lru_cache(maxsize=28)
def display_font(face, size):
    from PIL import ImageFont

    font = ImageFont.truetype(ASSETS / "fonts" / f"{face}.ttf", size)
    try:
        if face == "Fraunces":
            font.set_variation_by_axes([55, 720, 55, 1])
        else:
            font.set_variation_by_axes([650])
    except OSError:
        pass
    return font


class DisplayText(tk.Canvas):
    """用本地字体绘制大字，宽度不足时适度缩小。"""

    def __init__(self, parent, text="", *, size, height, bg, fg, face="Fraunces", center=False):
        super().__init__(parent, bg=bg, height=height, width=1, highlightthickness=0)
        self.text = text
        self.size = size
        self.ink = fg
        self.face = face
        self.center = center
        self.photo = None
        self.bind("<Configure>", lambda _event: self.draw())

    def set_text(self, text):
        if text != self.text:
            self.text = text
            self.draw()

    def draw(self):
        width, height = self.winfo_width(), self.winfo_height()
        if width < 12:
            return
        self.delete("all")
        if not self.text:
            self.photo = None
            return
        try:
            from PIL import Image, ImageDraw, ImageTk

            size = self.size
            font = display_font(self.face, size)
            left, top, right, bottom = font.getbbox(self.text)
            ratio = min(1, (width - 6) / max(1, right-left), (height - 4) / max(1, bottom-top))
            if ratio < 1:
                font = display_font(self.face, max(12, int(size * ratio)))
                left, top, right, bottom = font.getbbox(self.text)
            picture = Image.new("RGBA", (right-left+4, bottom-top+4))
            ImageDraw.Draw(picture).text((2-left, 2-top), self.text, fill=self.ink, font=font)
            self.photo = ImageTk.PhotoImage(picture, master=self)
            self.create_image(width/2 if self.center else 0, height/2, image=self.photo,
                              anchor="center" if self.center else "w")
        except (ImportError, OSError):
            family = "Segoe Print" if self.face == "Caveat" else "Georgia"
            size = min(self.size, int(width * 1.7 / len(self.text)))
            self.create_text(width/2 if self.center else 2, height/2, text=self.text,
                             fill=self.ink, anchor="center" if self.center else "w",
                             font=(family, -max(12, size), "bold"))


@lru_cache(maxsize=8)
def illustration_source(key):
    from PIL import Image

    with Image.open(ASSETS / "illustrations" / f"{key}.png") as picture:
        return picture.convert("RGB")


class Illustration(tk.Canvas):
    """绘制随窗口缩放的插画，并给缺图的环境提供原生图形。"""

    def __init__(self, parent, key, *, bg, height=1, fill=False):
        super().__init__(parent, bg=bg, height=height, width=1, highlightthickness=0)
        self.key = key
        self.fill = fill
        self.photo = None
        self.bind("<Configure>", lambda _event: self.draw())

    def draw(self):
        width, height = self.winfo_width(), self.winfo_height()
        self.delete("all")
        if min(width, height) < 10:
            return
        try:
            from PIL import ImageOps, ImageTk

            original = illustration_source(self.key)
            if self.fill:
                picture = ImageOps.fit(original, (width, height), centering=(0.5, 0.47))
            else:
                picture = ImageOps.contain(original, (width, height))
            self.photo = ImageTk.PhotoImage(picture, master=self)
            self.create_image(width/2, height/2, image=self.photo)
        except (ImportError, OSError):
            self._draw_fallback(width, height)

    def _draw_fallback(self, width, height):
        x, y, r = width/2, height/2, min(width, height)*0.30
        ink, orange, yellow, pink, blue = "#292127", "#ef663b", "#ffe17c", "#f6adbd", "#9796da"
        def ellipse(cx, cy, rx, ry, color, edge=ink, stroke=2):
            self.create_oval(cx-rx, cy-ry, cx+rx, cy+ry, fill=color, outline=edge, width=stroke)
        def line(*points, color=ink, stroke=3):
            self.create_line(*points, fill=color, width=stroke, capstyle="round", joinstyle="round")

        self.create_polygon(x-r*1.4, y+r*.40, x+r*1.45, y-r*.53, x+r*1.1, y+r*.43,
                            x-r*1.15, y+r*.92, fill=pink, outline="")
        if self.key == "clock":
            ellipse(x-r*.72, y-r*.82, r*.38, r*.20, orange)
            ellipse(x+r*.72, y-r*.82, r*.38, r*.20, orange)
            line(x-r*.42, y+r*.71, x-r*.72, y+r*1.20, stroke=6)
            line(x+r*.42, y+r*.71, x+r*.72, y+r*1.20, stroke=6)
            ellipse(x,y,r,r,orange)
            ellipse(x,y,r*.78,r*.78,yellow)
            line(x, y-r*.51, x, y, x+r*.47, y+r*.28, stroke=5)
        elif self.key == "alarms":
            for dx, dy, color in ((-.66,-.25,blue),(.45,.2,yellow)):
                self.create_rectangle(x+r*(dx-.55), y+r*(dy-.76), x+r*(dx+.54), y+r*(dy+.73),
                                      fill=color, outline=ink, width=2)
                ellipse(x+r*dx, y+r*(dy-.22), r*.28, r*.28, orange)
                line(x+r*(dx-.30),y+r*(dy+.35),x+r*(dx+.30),y+r*(dy+.35))
        elif self.key == "move":
            ellipse(x,y-r*.42,r*.26,r*.27,yellow)
            ellipse(x,y+r*.48,r*.44,r*.56,orange)
            for side in (-1,1):
                line(x+side*r*.24,y+r*.19,x+side*r*.71,y-r*.02,
                     x+side*r*.83,y-r*.86,stroke=7)
        else:
            ellipse(x,y-r*.10,r,r,orange)
            for i in range(7):
                angle = (i+1)*pi/8
                line(x+r*1.12*cos(angle),y-r*.10-r*1.12*sin(angle),
                     x+r*1.42*cos(angle),y-r*.10-r*1.42*sin(angle),stroke=2)
            self.create_polygon(x-r*1.6,y+r*.76,x-r*.7,y+r*.23,x+r*.7,y+r*.69,
                                x+r*1.60,y+r*.22,x+r*1.6,y+r*1.12,x-r*1.6,y+r*1.12,
                                fill=blue,outline="")


class AccentMark(tk.Canvas):
    """两张大幅页面上的手绘笔迹。"""

    def __init__(self, parent, *, bg, ink):
        super().__init__(parent, width=1, height=1, bg=bg, highlightthickness=0)
        self.ink = ink
        self.bind("<Configure>", self._draw)

    def _draw(self, event):
        self.delete("all")
        w, h = event.width, event.height
        if h < 24 or w < 60:
            return
        x, y = min(w*0.58, 300), h*0.57
        scale = min(1, w/470, h/85)
        self.create_line(x-63*scale, y+10*scale, x-25*scale, y-7*scale,
                         x+18*scale, y-12*scale, x+26*scale, y-2*scale,
                         x-11*scale, y+11*scale, x+30*scale, y+8*scale,
                         x+52*scale, y-3*scale, smooth=True, capstyle="round",
                         width=2, fill=self.ink)
        for dx, dy, r in ((75, -12, 13), (104, 7, 8), (-78, -4, 8)):
            a, b, radius = x+dx*scale, y+dy*scale, r*scale
            self.create_polygon(a,b-radius, a+radius*.24,b-radius*.24, a+radius,b,
                                a+radius*.24,b+radius*.24, a,b+radius,
                                a-radius*.24,b+radius*.24, a-radius,b,
                                a-radius*.24,b-radius*.24, fill=self.ink, outline="")
