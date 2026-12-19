"""醒动桌面窗口和闹钟业务。"""

from datetime import datetime
from time import monotonic
import sys
import tkinter as tk
from tkinter import ttk

from .artwork import AccentMark, DisplayText, Illustration
from .challenge import (
    Challenge, DemoCounter, DemoGesture, ERROR_TEXT, load_pose_counter, load_gesture_counter,
)
from .gesture_tasks import MANIFEST, hand_hint
from .settings import MODES, POSE, DIGITS, PICTURE, TWO_HAND, load_app_settings, validate_alarm
from .two_hand_stream import DemoTwoHands, TwoHandStream
from .two_hand_view import ReferencePhoto, tip_for
from .sound import AlarmSound, DEFAULT_TONE, TONES


PAPER = "#fff5e4"
WHITE = "#fffdf5"
INK = "#30212a"
MUTED = "#6f574d"
BORDER = "#e6d2bd"
PINK = "#fbd5e2"
PEACH = "#fcd0ad"
ORANGE = "#ed663b"
ORANGE_DARK = "#b03920"
LIME = "#ffdf75"
LILAC = "#e3e3fc"
MOVE_BG = "#ccd0fa"
HERO_BG = "#fdedcf"
PREVIEW = "#2d252c"
ALERT = "#893d31"
FONT = "Microsoft YaHei UI" if sys.platform == "win32" else "Noto Sans CJK SC"
NUMBERS = "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"


class AlarmApp:
    def __init__(self, root, demo=False, camera_index=0, store=None, factory=None, sound=None):
        self.root = root
        self.demo = demo
        self.factory = factory or (DemoCounter if demo else lambda: load_pose_counter(camera_index))
        self.gesture_factory = DemoGesture if demo else lambda: load_gesture_counter(camera_index)
        self.sound = sound or AlarmSound(root)
        self.two_hand_factory = DemoTwoHands if demo else lambda mode: TwoHandStream(camera_index, mode)
        if store is None:
            self.store, self.settings, startup_note = load_app_settings(demo)
        else:
            self.store = store
            self.settings, startup_note = store.load()
        self.session = None
        self.photo = None
        self.close_deadline = None
        self.shown_outcome = None
        self.ringing = False
        self.preview_after = None
        self.editing_alarm_id = None
        self._next_tick = None

        root.title("醒动 3.0")
        width = max(860, min(1110, root.winfo_screenwidth() - 70))
        height = max(600, min(702, root.winfo_screenheight() - 110))
        root.geometry(f"{width}x{height}")
        root.minsize(860, 600)
        root.configure(bg=PAPER)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)

        self.pages = {}
        self._build_shell()
        self._build_home()
        self._build_settings()
        self._build_guide()
        self._build_challenge()
        self._build_result()

        upcoming = self.settings.discard_expired(datetime.now())
        if upcoming != self.settings:
            self.settings = upcoming
            startup_note = "已清除关机或关闭应用期间错过的闹钟。"
            try:
                self.store.save(upcoming)
            except OSError:
                startup_note += " 旧记录暂时无法写回磁盘。"
        self.note.set(startup_note)
        self._open_navigation("home")
        self._tick()

    def _label(
        self, parent, text="", size=11, color=INK, bg=PAPER, bold=False,
        anchor="w", justify="left", font_family=FONT, **kwargs,
    ):
        return tk.Label(
            parent, text=text, bg=bg, fg=color, justify=justify, anchor=anchor,
            font=(font_family, size, "bold" if bold else "normal"), **kwargs,
        )

    def _button(self, parent, text, action, tone="paper"):
        normal, fg, hover = {
            "paper": (WHITE, INK, LILAC),
            "ink": (INK, WHITE, "#5a4350"),
            "lime": (LIME, INK, "#fff0a8"),
            "orange": (ORANGE, INK, "#ff956c"),
        }[tone]
        return tk.Button(
            parent, text=text, command=action, bg=normal, fg=fg,
            activebackground=hover, activeforeground=fg, disabledforeground="#81776f",
            font=(FONT, 11, "bold"), relief="flat", overrelief="flat", padx=14, pady=7, bd=0,
            highlightthickness=1, highlightbackground=BORDER, highlightcolor=ORANGE_DARK,
            cursor="hand2",
        )

    def _panel(self, parent, color=PAPER, **kwargs):
        return tk.Frame(parent, bg=color, highlightthickness=1, highlightbackground=BORDER, **kwargs)

    def _line(self, parent, color=INK):
        tk.Frame(parent, bg=color, height=1).pack(fill="x")

    def _entry(self, parent, value, width):
        return tk.Entry(
            parent, textvariable=value, width=width, bg=WHITE, fg=INK,
            insertbackground=INK, selectbackground=LILAC, selectforeground=INK,
            font=(NUMBERS, 18, "bold"), relief="flat", bd=8, highlightthickness=1,
            highlightbackground=BORDER, highlightcolor=ORANGE_DARK,
        )

    def _build_shell(self):
        header = tk.Frame(self.root, bg=PAPER)
        header.grid(row=0, column=0, sticky="ew", padx=30, pady=(13, 9))
        mark = tk.Canvas(header, width=32, height=32, bg=ORANGE, highlightthickness=0)
        mark.pack(side="left", padx=(0, 9))
        mark.create_arc(7, 10, 25, 28, start=0, extent=180, fill=WHITE, outline=WHITE)
        mark.create_line(5, 19, 27, 19, fill=WHITE, width=1)
        mark.create_line(16, 6, 16, 9, fill=WHITE, width=1)
        self._label(header, "醒动", 17, bold=True).pack(side="left")


        self.nav_buttons = {}
        self.mode_text = tk.StringVar()
        self._label(header, color=MUTED, size=9, textvariable=self.mode_text).pack(
            side="right", padx=(13, 0),
        )
        nav = tk.Frame(header, bg=PAPER)
        nav.pack(side="right")
        for key, title in (("home", "首页"), ("alarms", "闹钟管理"), ("guide", "动作指南")):
            button = self._button(nav, title, lambda screen=key: self._open_navigation(screen))
            button.pack(side="left", padx=(6, 0))
            self.nav_buttons[key] = button

        self.body = tk.Frame(self.root, bg=PAPER)
        self.body.grid(row=1, column=0, sticky="nsew", padx=30)
        self.body.columnconfigure(0, weight=1)
        self.body.rowconfigure(0, weight=1)
        self.note = tk.StringVar()
        self._label(
            self.root, size=9, color=ALERT, textvariable=self.note, wraplength=780,
        ).grid(row=2, column=0, sticky="ew", padx=30, pady=(7, 9))

    def _page(self, key):
        page = tk.Frame(self.body, bg=PAPER)
        page.grid(row=0, column=0, sticky="nsew")
        self.pages[key] = page
        return page

    def _select_page(self, key, locked=False):
        self.pages[key].tkraise()
        for name, button in self.nav_buttons.items():
            button.configure(
                state="disabled" if locked else "normal",
                bg=LIME if name == key else PAPER,
                fg=INK,
                highlightbackground=LIME if name == key else PAPER,
            )
        status = "挑战进行中" if locked and key == "challenge" else ""
        self.mode_text.set(("模拟模式  " if self.demo else "") + status)

    def _open_navigation(self, key):
        if self.session is not None and not self.session.can_leave:
            return
        self._stop_preview()
        self.session = None
        self._refresh_schedule()
        self._select_page(key)
        if key != "alarms" and self.note.get().startswith("正在修改 "):
            self.note.set("")

    def _build_home(self):
        page = self._page("home")
        hero = self._panel(page, WHITE)
        hero.pack(fill="both", expand=True, pady=(0, 12))
        hero.columnconfigure(0, weight=6, uniform="hero")
        hero.columnconfigure(1, weight=5, uniform="hero")
        hero.rowconfigure(0, weight=1)

        left = tk.Frame(hero, bg=WHITE, padx=25, pady=16)
        left.grid(row=0, column=0, sticky="nsew")
        self._label(left, "动作解锁闹钟", 11, ORANGE_DARK, WHITE, bold=True).pack(anchor="w", pady=(2, 0))
        DisplayText(left, "Rise & Move.", size=68, height=74, bg=WHITE, fg=INK).pack(fill="x")
        self.clock = DisplayText(left, size=154, height=127, bg=WHITE, fg=ORANGE_DARK)
        self.clock.pack(fill="x", pady=(4, 0))
        self.date_text = tk.StringVar()
        self._label(left, size=11, color=MUTED, bg=WHITE,
                    textvariable=self.date_text).pack(anchor="w", pady=(2, 5))
        self._label(left, "举手、比数字，或用单手和双手模仿图中的动作。", 10, MUTED, WHITE, wraplength=340).pack(anchor="w")
        actions = tk.Frame(left, bg=WHITE)
        actions.pack(anchor="w", pady=(13, 0))
        self._button(actions, "设置闹钟  →", self._show_settings, "orange").pack(side="left")
        self._button(actions, "立即试响", lambda: self._trial(use_saved=True)).pack(side="left", padx=8)
        AccentMark(left, bg=WHITE, ink="#d77c5e").pack(fill="both", expand=True, pady=(5, 0))

        story = tk.Frame(hero, bg=HERO_BG)
        story.grid(row=0, column=1, sticky="nsew")
        DisplayText(story, "Good morning!", size=51, height=69, bg=HERO_BG,
                    fg=INK, face="Caveat", center=True).pack(fill="x", pady=(4, 0))
        Illustration(story, "clock", bg=HERO_BG).pack(fill="both", expand=True)
        tk.Frame(story, bg=LIME, height=13).pack(fill="x")

        strip = self._panel(page, LIME, padx=17, pady=9)
        strip.pack(fill="x")
        self.home_alarm = tk.StringVar()
        self.home_detail = tk.StringVar()
        self._button(strip, "查看闹钟  →", self._show_settings).pack(side="right", padx=(8, 0))
        self._label(strip, size=13, bg=LIME, bold=True, textvariable=self.home_alarm).pack(anchor="w")
        self._label(strip, size=10, bg=LIME, textvariable=self.home_detail).pack(anchor="w", pady=(3, 0))

    def _page_heading(self, page, english, chinese, color=ORANGE_DARK):
        heading = tk.Frame(page, bg=PAPER)
        heading.pack(fill="x", pady=(0, 8))
        heading.columnconfigure(0, weight=1)
        DisplayText(heading, english, size=52, height=58, bg=PAPER, fg=INK).grid(
            row=0, column=0, sticky="ew",
        )
        self._label(heading, chinese, 12, color, bold=True).grid(
            row=0, column=1, sticky="se", padx=(10, 4), pady=(0, 8),
        )
        return heading

    def _build_settings(self):
        page = self._page("alarms")
        self._page_heading(page, "Alarm Book", "闹钟管理")
        body = tk.Frame(page, bg=PAPER)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=3, uniform="settings")
        body.columnconfigure(1, weight=2, uniform="settings")
        body.rowconfigure(0, weight=1)
        schedule = self._panel(body, WHITE, padx=16, pady=13)
        schedule.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        self.alarm_status = tk.StringVar()
        self._label(schedule, size=13, bg=WHITE, bold=True,
                    textvariable=self.alarm_status).pack(anchor="w", pady=(0, 9))
        self._build_alarm_list(schedule)

        form = self._panel(body, PEACH, padx=17, pady=11)
        form.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        self.form_title = tk.StringVar(value="新增闹钟")
        form_header = tk.Frame(form, bg=PEACH)
        form_header.pack(fill="x", pady=(0, 7))
        self._label(form_header, size=16, bg=PEACH, bold=True,
                    textvariable=self.form_title).pack(side="left")
        self._label(form_header, "解锁模式", 9, MUTED, PEACH).pack(side="right")
        self.time_value = tk.StringVar(value=self.settings.time_text)
        self.count_value = tk.StringVar(value=str(self.settings.target_count))

        self.challenge_mode = tk.StringVar(value=self.settings.challenge_mode)
        self.mode_buttons = {}
        modes = tk.Frame(form, bg=PEACH)
        modes.pack(fill="x", pady=(2, 8))
        for index, (key, title) in enumerate(MODES.items()):
            modes.columnconfigure(index % 2, weight=1, uniform="mode")
            button = self._button(modes, title, lambda k=key: self._set_mode(k))
            button.configure(padx=1, pady=3, font=(FONT, 10, "bold"))
            button.grid(row=index // 2, column=index % 2, sticky="ew", padx=2, pady=2)
            self.mode_buttons[key] = button

        fields = tk.Frame(form, bg=PEACH)
        fields.pack(fill="x", pady=(0, 7))
        fields.columnconfigure(0, weight=4)
        fields.columnconfigure(1, weight=3)
        self._label(fields, "响铃时间", bg=PEACH, bold=True).grid(row=0, column=0, sticky="w")
        self._label(fields, "目标", bg=PEACH, bold=True).grid(row=0, column=1, sticky="w")
        self._entry(fields, self.time_value, 6).grid(row=1, column=0, sticky="w", pady=(4, 0))
        self.count_input = self._entry(fields, self.count_value, 3)
        self.count_input.grid(row=1, column=1, sticky="w", pady=(4, 0))
        self.fixed_goal = self._label(fields, bg=PEACH, size=12, bold=True)
        self.fixed_goal.grid(row=1, column=1, sticky="w")
        self.mode_hint = tk.StringVar()
        self._label(form, textvariable=self.mode_hint, size=9, bg=PEACH,
                    wraplength=260).pack(anchor="w", pady=(0, 8))
        self._set_mode(self.challenge_mode.get())

        sounds = tk.Frame(form, bg=PEACH)
        sounds.pack(fill="x", pady=(0, 11))
        self._label(sounds, "铃声", bg=PEACH, bold=True).pack(side="left", padx=(0, 8))
        self.listen_button = self._button(sounds, "试听", self._toggle_preview, "lime")
        self.listen_button.configure(padx=10, pady=4, font=(FONT, 10, "bold"))
        self.listen_button.pack(side="right", padx=(8, 0))
        style = ttk.Style(self.root)
        style.configure("Tone.TCombobox", padding=(7, 5), arrowcolor=INK, arrowsize=14,
                        background=WHITE, bordercolor=BORDER, lightcolor=WHITE, darkcolor=WHITE)
        style.map("Tone.TCombobox", fieldbackground=[("readonly", WHITE)],
                  selectbackground=[("readonly", WHITE)], selectforeground=[("readonly", INK)])
        self.tone_menu = ttk.Combobox(
            sounds, state="readonly", style="Tone.TCombobox", font=(FONT, 10),
            width=8, values=[name for name, _ in TONES.values()],
        )
        self.tone_menu.pack(side="left", fill="x", expand=True)
        self.tone_menu.set(TONES[self.settings.ringtone][0])
        self.tone_menu.bind("<<ComboboxSelected>>", self._stop_preview)

        actions = tk.Frame(form, bg=PEACH)
        actions.pack(anchor="w")
        self.save_button = self._button(actions, "添加闹钟", self._schedule, "ink")
        self.save_button.pack(side="left")
        self._button(actions, "立即试响", self._trial).pack(side="left", padx=(7, 0))
        self.cancel_edit_button = self._button(actions, "放弃", self._cancel_edit)
        for button in actions.winfo_children():
            button.configure(padx=7, font=(FONT, 10, "bold"))

        Illustration(form, "alarms", bg=PEACH).pack(side="bottom", fill="both", expand=True, pady=(5, 0))

    def _selected_tone(self):
        index = self.tone_menu.current()
        return tuple(TONES)[index] if index >= 0 else DEFAULT_TONE

    def _toggle_preview(self):
        if self.preview_after is not None:
            self._stop_preview()
            return
        if self.ringing or (self.session is not None and not self.session.can_leave):
            return
        warning = self.sound.start(self._selected_tone())
        if warning:
            self.note.set(warning)
        self.listen_button.configure(text="停止")
        self.preview_after = self.root.after(8000, self._stop_preview)

    def _stop_preview(self, _event=None):
        # 正式响铃前撤销试听定时器，避免它随后误停闹钟。
        if self.preview_after is not None:
            self.root.after_cancel(self.preview_after)
            self.preview_after = None
            self.sound.stop()
            self.listen_button.configure(text="试听")

    def _set_mode(self, mode):
        self.challenge_mode.set(mode)
        for key, button in self.mode_buttons.items():
            button.configure(bg=LIME if key == mode else WHITE,
                             highlightbackground=INK if key == mode else BORDER)
        if mode == POSE:
            self.fixed_goal.grid_remove()
            self.count_input.grid()
        else:
            self.count_input.grid_remove()
            goals = {DIGITS: "随机 6 位", PICTURE: "随机 1 张", TWO_HAND: "随机挑战"}
            self.fixed_goal.configure(text=goals[mode])
            self.fixed_goal.grid()
        self.mode_hint.set({
            POSE: "举手再放下算 1 次，可设置 1 至 99 次。",
            DIGITS: "按顺序比数字，遇到重复数字先移开手。",
            PICTURE: "响铃后抽一张图，照着摆出单手手势。",
            TWO_HAND: "90% 抽到单个手势，10% 挑战 LOVE。",
        }[mode])

    def _build_alarm_list(self, parent):
        actions = tk.Frame(parent, bg=WHITE)
        actions.pack(side="bottom", fill="x", pady=(9, 0))
        self.edit_button = self._button(actions, "修改闹钟", self._edit_selected)
        self.edit_button.pack(side="left")
        self.cancel_alarm_button = self._button(actions, "删除闹钟", self._cancel_selected)
        self.cancel_alarm_button.pack(side="left", padx=(7, 0))

        area = self._panel(parent, WHITE)
        area.pack(fill="both", expand=True)
        area.columnconfigure(0, weight=1)
        area.rowconfigure(0, weight=1)
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(
            "Alarm.Treeview", background=WHITE, foreground=INK, fieldbackground=WHITE,
            borderwidth=0, bordercolor=WHITE, lightcolor=WHITE, darkcolor=WHITE,
            rowheight=38, font=(FONT, 11),
        )
        style.configure(
            "Alarm.Treeview.Heading", background=PINK, foreground=INK,
            bordercolor=PINK, lightcolor=PINK, darkcolor=PINK, padding=(9, 5), font=(FONT, 10, "bold"),
        )
        style.map("Alarm.Treeview", background=[("selected", LILAC)], foreground=[("selected", INK)])
        style.map("Alarm.Treeview.Heading", background=[("active", PINK)])
        style.configure(
            "Alarm.Vertical.TScrollbar", background=BORDER, troughcolor=WHITE, bordercolor=WHITE,
            lightcolor=BORDER, darkcolor=BORDER, arrowcolor=INK,
        )
        self.alarm_list = ttk.Treeview(
            area, columns=("due", "target", "ringtone"), show="headings", style="Alarm.Treeview",
            selectmode="browse", height=3,
        )
        self.alarm_list.heading("due", text="响铃时间", anchor="w")
        self.alarm_list.heading("target", text="解锁目标", anchor="center")
        self.alarm_list.heading("ringtone", text="铃声", anchor="center")
        self.alarm_list.column("due", width=170, minwidth=125)
        self.alarm_list.column("target", width=118, minwidth=98, anchor="center")
        self.alarm_list.column("ringtone", width=94, minwidth=80, anchor="center")
        self.alarm_list.tag_configure("even", background=PAPER)
        self.alarm_list.tag_configure("odd", background=WHITE)
        scrollbar = ttk.Scrollbar(
            area, orient="vertical", style="Alarm.Vertical.TScrollbar", command=self.alarm_list.yview,
        )
        def display_scrollbar(first, last):
            scrollbar.set(first, last)
            if float(first) <= 0 and float(last) >= 1:
                scrollbar.grid_remove()
            else:
                scrollbar.grid()

        self.alarm_list.configure(yscrollcommand=display_scrollbar)
        self.alarm_list.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.alarm_list.bind("<<TreeviewSelect>>", self._update_list_actions)
        self.empty_alarms = self._label(area, "还没有待响铃的闹钟", 11, MUTED, WHITE)
        self.empty_alarms.place(relx=0.5, rely=0.52, anchor="center")

    def _build_guide(self):
        page = self._page("guide")
        self._page_heading(page, "Move Guide", "动作指南")
        row = tk.Frame(page, bg=PAPER)
        row.pack(fill="x", pady=(0, 8))
        self.guide_buttons = []
        for n, text in enumerate(("双手举起", "单手数字与图片", "双手手势")):
            button = self._button(row, text, lambda i=n: self._switch_guide(i))
            button.configure(pady=4)
            button.pack(side="left", padx=(0, 7))
            self.guide_buttons.append(button)
        self.guide_footer = tk.Frame(page, bg=PAPER)
        self.guide_footer.pack(side="bottom", fill="x", pady=(10, 0))
        guide = tk.Frame(page, bg=PAPER)
        guide.pack(fill="both", expand=True)
        guide.columnconfigure(0, weight=1)
        guide.rowconfigure(0, weight=1)

        body = tk.Frame(guide, bg=PAPER)
        body.grid(row=0, column=0, sticky="nsew")
        body.columnconfigure(0, weight=4, uniform="guide")
        body.columnconfigure(1, weight=7, uniform="guide")
        body.rowconfigure(0, weight=1)
        side = self._panel(body, MOVE_BG, padx=9, pady=8)
        side.grid(row=0, column=0, sticky="nsew", padx=(0, 9))
        DisplayText(side, "A little stretch", size=32, height=42, bg=MOVE_BG, fg=INK,
                    face="Caveat", center=True).pack(fill="x")
        Illustration(side, "move", bg=MOVE_BG).pack(fill="both", expand=True)

        stack = tk.Frame(body, bg=PAPER)
        stack.grid(row=0, column=1, sticky="nsew")
        steps = (
            ("先放下", "放下双手，等待识别。", WHITE, False),
            ("举过肩", "双手举过肩，稍停一下。", PINK, True),
            ("再放下", "放下双手后，计数增加一次。", LIME, False),
        )
        for i, (title, description, color, raised) in enumerate(steps):
            card = self._panel(stack, color, padx=9, pady=4)
            card.pack(fill="both", expand=True, pady=(0, 6) if i < 2 else (0, 0))
            art = tk.Canvas(card, width=92, height=62, bg=color, highlightthickness=0)
            art.pack(side="left", fill="y")
            art.bind("<Configure>", lambda event, up=raised: self._paint_pose(event, up))
            content = tk.Frame(card, bg=color)
            content.pack(side="left", padx=(3, 0))
            self._label(content, title, 13, bg=color, bold=True).pack(anchor="w")
            self._label(content, description, 9, bg=color, wraplength=190).pack(anchor="w")

        reference = tk.Frame(guide, bg=PAPER)
        reference.grid(row=0, column=0, sticky="nsew")
        self.guides = [body, reference]
        self.guide_photos = []
        for number in range(10):
            r, c = divmod(number, 5)
            reference.columnconfigure(c, weight=1, uniform="digits")
            reference.rowconfigure(r, weight=1, uniform="hands")
            panel = self._panel(reference, WHITE)
            panel.grid(row=r, column=c, sticky="nsew", padx=3, pady=3)
            self._label(panel, str(number), 14, ORANGE_DARK, WHITE, bold=True,
                        anchor="center", font_family=NUMBERS).pack(fill="x")
            self._label(panel, hand_hint(number), 9, INK, WHITE, anchor="center",
                        justify="center", wraplength=134).pack(side="bottom", fill="x", pady=4)
            try:
                from PIL import Image, ImageTk
                with Image.open(MANIFEST.parent / f"digit_{number}.png") as image:
                    image.thumbnail((142, 70))
                    photo = ImageTk.PhotoImage(image, master=self.root)
                self.guide_photos.append(photo)
                self._label(panel, image=photo, anchor="center", bg=WHITE).pack(fill="both", expand=True)
            except (ImportError, OSError, ValueError, tk.TclError):
                self._label(panel, "图例缺失", 9, ALERT, WHITE, anchor="center").pack(fill="x")
        duo = tk.Frame(guide, bg=PAPER)
        duo.grid(row=0, column=0, sticky="nsew")
        self.guides.append(duo)
        self.gallery = {}
        self.guide_key = None
        self.guide_bottom = bottom = tk.Frame(self.guide_footer, bg=PAPER)
        self._button(bottom, "立即试响  →", lambda: self._trial(use_saved=True), "ink").pack(side="right")
        self._label(bottom, "举手用双手，数字与图片只用一只手。重复数字先移开手。", 10, MUTED).pack(side="left")
        self.duo_bottom = bottom = tk.Frame(self.guide_footer, bg=PAPER)
        self.love_button = self._button(bottom, "试响 LOVE", lambda: self._try_hand("love"), "ink")
        self.love_button.pack(side="right")
        self.try_photo = self._button(bottom, "试响本图", lambda: self._try_hand(self.guide_key), "orange")
        self.try_photo.pack(side="right", padx=8)
        self._label(bottom, "单个手势保持 1 秒。LOVE 按顺序每步保持 0.8 秒。", 10, MUTED).pack(side="left")
        self._switch_guide(0)

    def _try_hand(self, key):
        self._start(1, mode=TWO_HAND, ringtone=self.settings.ringtone, hand_mode=key)

    def _build_gallery(self):
        from two_hand_recognition.recognizer import ASSETS, ITEMS

        duo = self.guides[2]
        duo.columnconfigure(0, weight=5, uniform="photo")
        duo.columnconfigure(1, weight=6, uniform="photo")
        duo.rowconfigure(0, weight=1)
        example = self._panel(duo, WHITE, padx=12, pady=9)
        example.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        self.photo_name = self._label(example, size=14, bg=WHITE, bold=True, anchor="center")
        self.photo_name.pack(fill="x")
        self.photo_tip = self._label(example, bg=WHITE, color=MUTED, size=10, anchor="center",
                                     justify="center", wraplength=315)
        self.photo_tip.pack(side="bottom", fill="x")
        self.guide_image = ReferencePhoto(example, WHITE)
        self.guide_image.pack(fill="both", expand=True, pady=6)
        menu = self._panel(duo, LILAC, padx=11, pady=8)
        menu.grid(row=0, column=1, sticky="nsew")
        DisplayText(menu, "Two hands", size=35, height=40, bg=LILAC, fg=INK,
                    face="Caveat", center=True).pack(fill="x")
        rows = tk.Frame(menu, bg=LILAC)
        rows.pack(fill="both", expand=True)
        for i, item in enumerate(ITEMS):
            key = item["id"]
            text = f'{i+1:02}   {item["name"]}'
            button = self._button(rows, text, lambda k=key: self._choose_photo(k))
            button.configure(font=(FONT, 10, "bold"), anchor="w", padx=10, pady=0)
            row, col = divmod(i, 2)
            rows.columnconfigure(col, weight=1, uniform="choice")
            rows.rowconfigure(row, weight=1, uniform="item")
            button.grid(row=row, column=col, padx=3, pady=2, sticky="nsew")
            self.gallery[key] = (button, text, ASSETS / item["image"])
        self._choose_photo(next(iter(self.gallery)))

    def _choose_photo(self, key):
        self.guide_key = key
        for name, (button, _, _) in self.gallery.items():
            button.configure(bg=LIME if name == key else WHITE)
        _, title, path = self.gallery[key]
        self.photo_name.configure(text=title)
        try:
            self.guide_image.show(path)
        except (OSError, ValueError, tk.TclError):
            self.photo_tip.configure(text="参考图读取失败，请检查图片文件。")
            self.try_photo.configure(state="disabled")
        else:
            self.photo_tip.configure(text=tip_for(key))
            self.try_photo.configure(state="normal")

    def _switch_guide(self, index):
        if index == 2 and not self.gallery:
            try:
                self._build_gallery()
            except (ImportError, OSError, ValueError, KeyError, StopIteration) as error:
                self.note.set(f"无法加载双手图例，请检查资源文件。{error}")
                return
        self.guides[index].tkraise()
        self.guide_bottom.pack_forget()
        self.duo_bottom.pack_forget()
        footer = self.duo_bottom if index == 2 else self.guide_bottom
        footer.pack(fill="x")
        for n, button in enumerate(self.guide_buttons):
            button.configure(bg=LIME if n == index else WHITE)

    def _paint_pose(self, event, raised):
        canvas, w, h = event.widget, event.width, event.height
        canvas.delete("all")
        cx, cy = w*0.5, h*0.52
        scale = min(0.65, h/114)
        def draw_line(*points):
            pairs = zip(points[::2], points[1::2])
            mapped = [value for x, y in pairs for value in (cx+x*scale, cy+y*scale)]
            canvas.create_line(*mapped, fill=INK, width=3, capstyle="round", joinstyle="round")

        for side in (-1, 1):
            draw_line(side*14, -9, side*31, -16 if raised else 11,
                      side*36, -44 if raised else 31)
            draw_line(0, 25, side*15, 48)
        draw_line(-15,-9,15,-9)
        draw_line(0,-9,0,25)
        canvas.create_oval(cx-11*scale, cy-37*scale, cx+11*scale, cy-15*scale,
                           fill=WHITE, outline=INK, width=2)

    def _build_challenge(self):
        page = self._page("challenge")
        page.columnconfigure(0, weight=3, uniform="challenge")
        page.columnconfigure(1, weight=2, uniform="challenge")
        page.rowconfigure(0, weight=1)

        video = self._panel(page, PREVIEW, padx=13, pady=13)
        video.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        self._label(video, "识别模拟" if self.demo else "摄像头预览", 11, WHITE, PREVIEW,
                    bold=True).pack(anchor="w", pady=(0, 9))
        self._line(video, "#645750")
        if self.demo:
            self.keypad = tk.Frame(video, bg=PREVIEW)
            for i in range(10):
                self.keypad.columnconfigure(i % 5, weight=1, uniform="key")
                self._button(self.keypad, str(i), lambda d=i: self._demo_digit(d)).grid(
                    row=i // 5, column=i % 5, padx=3, pady=3, sticky="ew")
            self._button(self.keypad, "移开手", lambda: self._demo_digit(None), "lime").grid(
                row=2, column=0, columnspan=5, padx=3, pady=3, sticky="ew")
            Illustration(video, "move", bg=PREVIEW).pack(fill="both", expand=True, pady=(8, 4))
        self.preview = self._label(video, bg=PREVIEW, color=WHITE, anchor="center", justify="center")
        self.preview.pack(fill="both", expand=not self.demo, pady=(3, 0))

        card = self._panel(page, LILAC, padx=15, pady=13)
        card.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        actions = tk.Frame(card, bg=LILAC)
        actions.pack(side="bottom", fill="x", pady=(6, 0))
        self.stop_button = self._button(actions, "手动停止", lambda: self._finish("stopped"))
        self.stop_button.pack(side="left")
        if self.demo:
            self.simulate_button = self._button(actions, "模拟完成一次", self._simulate, "lime")
        self.challenge_source = tk.StringVar()
        self._label(card, size=10, color=MUTED, bg=LILAC,
                    textvariable=self.challenge_source).pack(anchor="w")
        self._build_two_hand_card(card)
        self.standard_panel = tk.Frame(card, bg=LILAC)
        card = self.standard_panel
        self.challenge_title = DisplayText(card, size=50, height=56, bg=LILAC, fg=INK)
        self.challenge_title.pack(fill="x")
        self.progress_text = tk.StringVar()
        self.progress_display = DisplayText(card, size=62, height=60, bg=LILAC, fg=ORANGE_DARK)
        self.progress_display.pack(fill="x")
        self.bar = tk.Canvas(card, height=15, bg=LILAC, highlightthickness=0)
        self.bar.pack(fill="x", pady=(2, 8))
        self.feedback = tk.StringVar()
        self._label(video, textvariable=self.feedback, size=10, color=LIME,
                    bg=PREVIEW, anchor="center").pack(side="bottom", fill="x", before=self.preview)
        self.task_panel = tk.Frame(card, bg=LILAC)
        self.task_panel.pack(fill="x")
        self.digit_tiles = []
        for i in range(6):
            self.task_panel.columnconfigure(i, weight=1, uniform="digits")
            tile = self._label(self.task_panel, size=19, font_family=NUMBERS,
                               anchor="center", bold=True, pady=4)
            self.digit_tiles.append(tile)
        self.target_image = self._label(self.task_panel, bg=LILAC, anchor="center")
        self.prompt = tk.StringVar()
        self.hint = tk.StringVar()
        self._label(card, size=13, bg=LILAC, bold=True, textvariable=self.prompt,
                    wraplength=252).pack(anchor="w", pady=(4, 2))
        self._label(card, textvariable=self.hint, size=10, color=MUTED, bg=LILAC,
                    wraplength=252).pack(anchor="w")
        self.digit_example = self._label(card, bg=LILAC, anchor="center")
        self.guide_digit = None
        self.pose_art = Illustration(card, "move", bg=LILAC)

    def _build_two_hand_card(self, card):
        self.duo_panel = panel = tk.Frame(card, bg=LILAC)
        self.duo_heading = DisplayText(panel, size=42, height=48, bg=LILAC, fg=INK)
        self.duo_heading.pack(fill="x")
        self.letters = tk.Frame(panel, bg=LILAC)
        self.letter_tiles = []
        for i in range(4):
            tile = self._label(self.letters, bg=WHITE, font_family=NUMBERS, size=15,
                               bold=True, anchor="center", pady=3)
            tile.grid(row=0, column=i, sticky="ew", padx=2)
            self.letters.columnconfigure(i, weight=1, uniform="letter")
            self.letter_tiles.append(tile)
        self.duo_target = self._label(panel, size=12, bg=LILAC, bold=True)
        self.duo_target.pack(fill="x", pady=4)
        self.duo_tip = self._label(panel, size=10, bg=LILAC, color=MUTED, wraplength=258)
        self.duo_tip.pack(side="bottom", fill="x")
        self.hold_bar = tk.Canvas(panel, height=11, bg=WHITE, highlightthickness=0)
        self.hold_bar.pack(side="bottom", fill="x", pady=5)
        self.hold_text = self._label(panel, size=11, bg=LILAC, bold=True)
        self.hold_text.pack(side="bottom", fill="x")
        self.duo_image = ReferencePhoto(panel, LILAC)
        self.duo_image.pack(fill="both", expand=True, pady=(0, 6))

    def _render_two_hands(self, session):
        p = session.two_progress
        if p is None:
            return
        from two_hand_recognition.recognizer import NAMES

        if self.displayed_step != p.index:
            self.duo_image.show(p.image_path)
            love = len(p.sequence) > 1
            self.duo_heading.set_text("LOVE" if love else "Two hands")
            if love:
                self.letters.pack(fill="x", before=self.duo_target)
                for i, key in enumerate(p.sequence):
                    tile = self.letter_tiles[i]
                    tile.configure(text=NAMES[key][-1], fg=WHITE if i == p.index else INK,
                                   bg=INK if i == p.index else LIME if i < p.index else WHITE)
            self.duo_target.configure(text=f"{NAMES[p.target]}    ·    已完成 {p.index} / {len(p.sequence)}")
            self.duo_tip.configure(text=tip_for(p.target))
            self.displayed_step = p.index
            self.root.after_idle(lambda: session.displayed(p.index))
        self.progress_text.set(f"{p.index} / {len(p.sequence)}")
        seconds = "0.8" if len(p.sequence) > 1 else "1"
        self.hold_text.configure(text=f"保持 {seconds} 秒     {int(100*p.hold)}%")
        self.hold_bar.delete("all")
        self.hold_bar.create_rectangle(0, 0, self.hold_bar.winfo_width()*p.hold, 11,
                                       fill=ORANGE, outline="")
        label = NAMES.get(p.recognized, "未识别")
        if p.recognized == p.target:
            hint = "保持住"
        elif p.hold:
            hint = "已暂停，请恢复手势"
        elif session.hand_count < 2:
            hint = "请让双手同时入镜"
        else:
            hint = "请模仿右侧图片"
        self.feedback.set(f"当前识别   {label}     ·     {hint}")
        self._preview(session.frame)

    def _configure_task(self):
        session = self.session
        mode = session.mode
        self.feedback.set("")
        self.standard_panel.pack_forget()
        self.duo_panel.pack_forget()
        if mode == TWO_HAND:
            self.displayed_step = None
            self.duo_panel.pack(fill="both", expand=True)
            self.duo_heading.set_text("Two hands")
            self.duo_target.configure(text="正在准备挑战…")
            self.duo_image.show(None)
            self.letters.pack_forget()
            self.hold_bar.delete("all")
            self.hold_text.configure(text="")
            self.duo_tip.configure(text="")
        else:
            self.standard_panel.pack(fill="both", expand=True)
        self.challenge_title.set_text({
            POSE: "Let's move!", DIGITS: "Six in a row.", PICTURE: "Match it!", TWO_HAND: "",
        }[mode])
        for tile in self.digit_tiles:
            tile.grid_remove()
        self.target_image.grid_remove()
        self.target_image.configure(image="")
        self.card_photo = None
        self.pose_art.pack_forget()
        self.digit_example.pack_forget()
        self.guide_digit = None
        if self.demo:
            self.keypad.pack_forget()
            self.simulate_button.pack_forget()
            if mode in (POSE, TWO_HAND):
                self.simulate_button.configure(text="模拟保持" if mode == TWO_HAND else "模拟完成一次")
                self.simulate_button.pack(side="left", padx=(7, 0))
            else:
                self.keypad.pack(side="bottom", fill="x", before=self.preview, pady=(5, 0))
        if mode == POSE:
            self.hint.set("按按钮模拟计数。" if self.demo else "让双肩和双手入镜，动作到位后稍停。")
            if not self.demo:
                self.pose_art.pack(fill="both", expand=True, pady=(3, 0))
        elif mode == DIGITS:
            for i, tile in enumerate(self.digit_tiles):
                tile.configure(text=str(session.task.sequence[i]))
                tile.grid(row=0, column=i, sticky="ew", padx=2, pady=6)
            self._update_tiles()
        elif session.task:
            from PIL import Image, ImageTk
            with Image.open(session.task.card.image) as picture:
                picture.thumbnail((258, 128))
                self.card_photo = ImageTk.PhotoImage(picture, master=self.root)
            self.target_image.configure(image=self.card_photo)
            self.target_image.grid(row=0, column=0, columnspan=6, sticky="ew", pady=3)
            self.hint.set("只用一只手，保持片刻。")

    def _update_tiles(self):
        task = self.session.task
        for i, tile in enumerate(self.digit_tiles):
            active = i == task.current_index
            tile.configure(bg=INK if active else LIME if i < task.current_index else WHITE,
                           fg=WHITE if active else INK)
        if task.complete:
            return
        digit = task.sequence[task.current_index]
        if self.guide_digit == digit:
            return
        self.guide_digit = digit
        self.hint.set(hand_hint(digit) + "。")
        # 数字模式配图只用于教学，图片缺失时仍能按文字挑战。
        try:
            from PIL import Image, ImageTk
            with Image.open(MANIFEST.parent / f"digit_{digit}.png") as picture:
                picture.thumbnail((228, 112))
                self.example_photo = ImageTk.PhotoImage(picture, master=self.root)
            self.digit_example.configure(image=self.example_photo)
            self.digit_example.pack(fill="both", expand=True, pady=4)
        except (ImportError, OSError, ValueError, tk.TclError):
            self.digit_example.pack_forget()

    def _demo_digit(self, digit):
        if self.demo and self.session and self.session.outcome is None:
            self.session.simulate_digit(digit)
            self._render_session()

    def _build_result(self):
        page = self._page("result")
        outer = self._panel(page, WHITE)
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=3, uniform="result")
        outer.columnconfigure(1, weight=2, uniform="result")
        outer.rowconfigure(0, weight=1)
        card = tk.Frame(outer, bg=WHITE, padx=21, pady=20)
        card.grid(row=0, column=0, sticky="nsew")
        self.result_title = tk.StringVar()
        self.result_detail = tk.StringVar()
        self.result_cleanup = tk.StringVar()
        self.result_headline = DisplayText(card, size=70, height=91, bg=WHITE, fg=INK)
        self.result_headline.pack(fill="x", pady=(9, 2))
        self._label(card, size=17, color=ORANGE_DARK, bg=WHITE, bold=True,
                    textvariable=self.result_title).pack(anchor="w", pady=(0, 9))
        self._label(card, size=11, color=MUTED, bg=WHITE, textvariable=self.result_detail,
                    wraplength=321).pack(anchor="w", pady=(0, 9))
        self._label(card, size=9, color=ALERT, bg=WHITE, textvariable=self.result_cleanup,
                    wraplength=321).pack(anchor="w", pady=(0, 5))
        actions = tk.Frame(card, bg=WHITE)
        actions.pack(anchor="w")
        self.return_button = self._button(actions, "返回闹钟", self._show_settings, "orange")
        self.return_button.pack(side="left")
        self.try_again = self._button(actions, "重新挑战", self._restart_challenge, "lime")
        self.retry_button = self._button(actions, "重试释放摄像头", self._retry_cleanup)
        AccentMark(card, bg=WHITE, ink="#cc6c8c").pack(fill="both", expand=True, pady=(6, 0))

        artwork = tk.Frame(outer, bg=PINK)
        artwork.grid(row=0, column=1, sticky="nsew")
        Illustration(artwork, "sunrise", bg=PINK, fill=True).pack(fill="both", expand=True)
        footer = tk.Frame(artwork, bg=LIME, padx=12, pady=7)
        footer.pack(fill="x", side="bottom")
        self._label(footer, "本轮进度", size=10, bg=LIME).pack(side="left")
        self.result_reps = tk.StringVar()
        self._label(footer, size=17, bg=LIME, bold=True, font_family=NUMBERS,
                    textvariable=self.result_reps).pack(side="right")

    def _show_settings(self):
        self._open_navigation("alarms")

    def _refresh_schedule(self):
        alarms = sorted(self.settings.alarms, key=lambda alarm: alarm.scheduled_at)
        self.alarm_status.set(f"待响铃闹钟（{len(alarms)}）" if alarms else "暂无待响铃闹钟")
        if alarms:
            first = alarms[0]
            self.home_alarm.set(first.scheduled_at.strftime("下一次响铃  %H:%M"))
            self.home_detail.set(
                f"{first.scheduled_at:%m月%d日}   ·   {first.goal}"
                f"   ·   共 {len(alarms)} 条待响铃",
            )
            self.empty_alarms.place_forget()
        else:
            self.home_alarm.set("暂无待响铃闹钟")
            self.home_detail.set("前往闹钟管理，选择时间和解锁模式。")
            self.empty_alarms.place(relx=0.5, rely=0.52, anchor="center")
        selected = self.alarm_list.selection()
        for row in self.alarm_list.get_children():
            self.alarm_list.delete(row)
        for i, alarm in enumerate(alarms):
            self.alarm_list.insert(
                "", "end", iid=alarm.alarm_id,
                values=(alarm.scheduled_at.strftime("%m月%d日  %H:%M"), alarm.goal,
                        TONES[alarm.ringtone][0]),
                tags=("even" if i % 2 else "odd",),
            )
        if selected and self.alarm_list.exists(selected[0]):
            self.alarm_list.selection_set(selected[0])
        self._update_list_actions()
        if self.editing_alarm_id is not None and not self.alarm_list.exists(self.editing_alarm_id):
            self._cancel_edit()

    def _update_list_actions(self, _event=None):
        enabled = "normal" if self.alarm_list.selection() else "disabled"
        self.edit_button.configure(state=enabled)
        self.cancel_alarm_button.configure(state=enabled)

    def _selected_alarm(self):
        selection = self.alarm_list.selection()
        if not selection:
            return None
        return next((alarm for alarm in self.settings.alarms if alarm.alarm_id == selection[0]), None)

    def _edit_selected(self):
        alarm = self._selected_alarm()
        if alarm is None:
            return
        self._stop_preview()
        self.editing_alarm_id = alarm.alarm_id
        self.tone_menu.set(TONES[alarm.ringtone][0])
        self.time_value.set(alarm.scheduled_at.strftime("%H:%M"))
        self.count_value.set(str(alarm.target_count))
        self._set_mode(alarm.challenge_mode)
        self.form_title.set("修改闹钟")
        self.save_button.configure(text="保存修改")
        self.cancel_edit_button.pack(side="left", padx=(5, 0))
        when = alarm.scheduled_at.strftime("%m月%d日 %H:%M")
        self.note.set(f"正在修改 {when} 的闹钟。")

    def _leave_edit_mode(self):
        self.editing_alarm_id = None
        self.form_title.set("新增闹钟")
        self.save_button.configure(text="添加闹钟")
        self.cancel_edit_button.pack_forget()
        self.note.set("")

    def _cancel_edit(self):
        self._stop_preview()
        self.tone_menu.set(TONES[self.settings.ringtone][0])
        self.time_value.set(self.settings.time_text)
        self.count_value.set(str(self.settings.target_count))
        self._set_mode(self.settings.challenge_mode)
        self._leave_edit_mode()

    def _save(self, settings):
        try:
            self.store.save(settings)
        except OSError as error:
            self.note.set(f"设置保存失败，请检查本地目录是否可写。\n{error}")
            return False
        self.settings = settings
        self._refresh_schedule()
        return True

    def _schedule(self):
        self._stop_preview()
        alarm_id = self.editing_alarm_id
        try:
            updated = self.settings.schedule(
                self.time_value.get(), self.count_value.get(), datetime.now(), alarm_id,
                self.challenge_mode.get(), self._selected_tone(),
            )
        except ValueError as error:
            self.note.set(str(error))
            return
        if self._save(updated):
            self.time_value.set(updated.time_text)
            self.count_value.set(str(updated.target_count))
            self._leave_edit_mode()
            self.note.set("闹钟已修改。" if alarm_id else "已添加一条闹钟。")

    def _cancel_selected(self):
        self._stop_preview()
        alarm = self._selected_alarm()
        if alarm is not None and self._save(self.settings.remove(alarm.alarm_id)):
            self.note.set("已取消选中的闹钟。")

    def _trial(self, use_saved=False):
        mode = self.settings.challenge_mode if use_saved else self.challenge_mode.get()
        target = self.settings.target_count
        if mode == POSE and not use_saved:
            try:
                _, target = validate_alarm("00:00", self.count_value.get())
            except ValueError as error:
                self.note.set(str(error))
                return
        ringtone = self.settings.ringtone if use_saved else self._selected_tone()
        self._start(target, mode=mode, ringtone=ringtone)

    def _restart_challenge(self):
        target, mode, ringtone, hand_mode = self.last_challenge
        self._start(target, mode=mode, ringtone=ringtone, hand_mode=hand_mode)

    def _start(self, target, alarm=None, mode=POSE, ringtone=DEFAULT_TONE, hand_mode="random"):
        if self.session is not None and not self.session.can_leave:
            return
        self._stop_preview()
        if alarm is not None:
            # 到点时若下拉列表还展开着，先将鼠标焦点还给挑战页。
            if self.tone_menu.instate(["pressed"]):
                self.tone_menu.tk.call("ttk::combobox::Unpost", self.tone_menu)
            mode = alarm.challenge_mode
            ringtone = alarm.ringtone
        self.photo = None
        text = "正在等待摄像头画面…"
        if self.demo:
            text = "点击「模拟完成一次」推进计数" if mode == POSE else "点击数字模拟手势，重复时先点「移开手」"
            if mode == TWO_HAND:
                text = "每一步点击一次「模拟保持」"
        self.preview.configure(image="", text=text)
        factory = self.factory if mode == POSE else self.gesture_factory
        if mode == TWO_HAND:
            factory = lambda: self.two_hand_factory(hand_mode)
        self.last_challenge = (target, mode, ringtone, hand_mode)
        self.try_again.pack_forget()
        self.session = Challenge(factory, target, self.demo, mode=mode)
        self.shown_outcome = None
        source = alarm.scheduled_at.strftime("预定闹钟  %H:%M") if alarm else "立即试响"
        self.challenge_source.set(f"{source}    /    {MODES[mode]}")
        try:
            self._configure_task()
        except (OSError, ValueError, tk.TclError) as error:
            self.session.finish("error", f"手势图显示失败。{error}")
        if self.session.outcome:
            self._render_session()
            return
        self.progress_text.set(f"0 / {self.session.target}")
        self.progress_display.set_text(self.progress_text.get())
        self.prompt.set("模拟模式已开启" if self.demo else self.session.prompt)
        self._select_page("challenge", locked=True)
        self.ringing = True
        self.note.set(self.sound.start(ringtone))

    def _simulate(self):
        if self.session:
            self.session.simulate_rep()

    def _finish(self, outcome):
        if self.session is not None:
            self.session.finish(outcome)
        self._silence()

    def _silence(self):
        if self.ringing:
            self.sound.stop()
            self.ringing = False

    def _preview(self, frame):
        if frame is None:
            return
        from PIL import Image, ImageTk

        picture = Image.fromarray(frame[:, :, ::-1])
        picture.thumbnail((max(1, self.preview.winfo_width()), max(1, self.preview.winfo_height())))
        self.photo = ImageTk.PhotoImage(picture)
        self.preview.configure(image=self.photo, text="")

    def _render_session(self):
        session = self.session
        if session.outcome is None and session.mode == TWO_HAND:
            try:
                self._render_two_hands(session)
                return
            except (ImportError, OSError, ValueError, TypeError, KeyError, tk.TclError) as error:
                session.finish("error", f"无法显示双手挑战。{error}")
        if session.outcome is None:
            self.progress_text.set(f"{session.count} / {session.target}")
            self.progress_display.set_text(self.progress_text.get())
            self.prompt.set("模拟计数" if self.demo and session.mode == POSE else session.prompt)
            if session.mode == DIGITS:
                self._update_tiles()
            if session.task:
                if session.task.need_release:
                    self.feedback.set("请让手完全离开画面，等提示变化后再伸手")
                else:
                    self.feedback.set(session.task.feedback or "一只手入镜，保持手势稳定")
            width = max(1, self.bar.winfo_width())
            self.bar.delete("all")
            self.bar.create_rectangle(0, 2, width, 14, fill=WHITE, outline=BORDER)
            if session.count:
                self.bar.create_rectangle(
                    1, 3, max(1, (width-1) * session.count / session.target), 14, fill=ORANGE, outline="",
                )
            try:
                self._preview(session.frame)
            except (ImportError, ValueError, TypeError, tk.TclError) as error:
                session.finish("error", f"无法显示摄像头画面。\n{error}")
            if session.outcome is None:
                return
        if self.shown_outcome is None:
            self.shown_outcome = session.outcome
            self._silence()
            self.note.set("")
            self.preview.configure(image="", text="")
            self.photo = None
            count = f"已完成 {session.count} / {session.target} 次"
            if session.mode == DIGITS:
                count = f"数字手势已完成 {session.count} / 6 位"
            elif session.mode == PICTURE and session.task:
                count = f"图片目标「{session.task.card.name}」"
            elif session.mode == TWO_HAND:
                name = "LOVE" if session.target == 4 else "双手手势"
                count = f"{name} 已完成 {session.count} / {session.target} 步"
            if session.outcome == "completed":
                self.result_title.set("挑战完成")
                self.result_detail.set(f"{count}，闹钟已自动关闭。")
            elif session.outcome == "stopped":
                self.result_title.set("已手动停止")
                self.result_detail.set(f"{count}，铃声已停止。")
            else:
                self.result_title.set("识别中断")
                self.result_detail.set(f"{session.error}\n铃声已停止。")
            self.result_headline.set_text({
                "completed": "All done!", "stopped": "Stopped.", "error": "Try again.",
            }[session.outcome])
            self.result_reps.set(f"{session.count} / {session.target}")
            self._select_page("result", locked=True)

        state = "normal" if session.can_leave else "disabled"
        self.return_button.configure(state=state)
        if session.can_leave and session.outcome == "error" and not self.try_again.winfo_manager():
            self.try_again.pack(side="left", padx=(8, 0))
        for button in self.nav_buttons.values():
            button.configure(state=state)
        if session.cleanup_error:
            self.result_cleanup.set(ERROR_TEXT["STOP_TIMEOUT"])
            if not self.retry_button.winfo_manager():
                self.retry_button.pack(side="left", padx=(8, 0))
        else:
            self.retry_button.pack_forget()
            self.result_cleanup.set("" if session.can_leave else "正在结束识别并释放摄像头…")

    def _retry_cleanup(self):
        self.session.retry_cleanup()

    def _tick(self):
        self._next_tick = None
        now = datetime.now()
        clock_text = now.strftime("%H:%M")
        self.clock.set_text(clock_text)
        self.date_text.set(now.strftime("%Y 年 %m 月 %d 日") + f"   星期{'一二三四五六日'[now.weekday()]}")
        if self.session is not None:
            self.session.tick()
            self._render_session()

        if self.close_deadline is not None:
            if (
                self.session is None or self.session.ready_to_close
                or monotonic() >= self.close_deadline
            ):
                self.root.destroy()
                return
        elif self.session is None or self.session.can_leave:
            alarm = self.settings.next_due(now)
            if alarm is not None:
                self._ring_scheduled(alarm)
        self._next_tick = self.root.after(60, self._tick)

    def _ring_scheduled(self, alarm):
        # 其余到点的闹钟继续留在列表中，等当前挑战释放摄像头后再触发。
        updated = self.settings.remove(alarm.alarm_id)
        saved = self._save(updated)
        if not saved:
            self.settings = updated
            note = self.note.get()
            self._refresh_schedule()
        self._start(alarm.target_count, alarm)
        if not saved:
            self.note.set(note)

    def close(self):
        self._stop_preview()
        if self.session is None or self.session.ready_to_close:
            self._silence()
            if self._next_tick is not None:
                self.root.after_cancel(self._next_tick)
                self._next_tick = None
            self.root.destroy()
            return
        if self.close_deadline is None:
            self._finish("stopped")
            self.close_deadline = monotonic() + 7
