"""醒动桌面窗口和闹钟业务。"""

from datetime import datetime
from time import monotonic
import sys
import tkinter as tk
from tkinter import ttk

from .artwork import AccentMark, DisplayText, Illustration
from .challenge import Challenge, DemoCounter, ERROR_TEXT, load_pose_counter
from .settings import SettingsStore, settings_path, validate_alarm
from .sound import AlarmSound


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
        self.sound = sound or AlarmSound(root)
        self.store = store or SettingsStore(settings_path(demo))
        self.settings, startup_note = self.store.load()
        self.session = None
        self.photo = None
        self.close_deadline = None
        self.shown_outcome = None
        self.ringing = False
        self.editing_alarm_id = None
        self._next_tick = None

        root.title("醒动 · 动作解锁闹钟")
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
        self._label(header, "动作解锁闹钟", 9, MUTED).pack(side="left", padx=(10, 0))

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
        self.session = None
        self._refresh_schedule()
        self._select_page(key)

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
        self._label(left, "到点响铃，完成动作后自动停铃。", 10, MUTED, WHITE).pack(anchor="w")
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
        self._label(form, size=16, bg=PEACH, bold=True,
                    textvariable=self.form_title).pack(anchor="w", pady=(0, 7))
        self.time_value = tk.StringVar(value=self.settings.time_text)
        self.count_value = tk.StringVar(value=str(self.settings.target_count))

        fields = tk.Frame(form, bg=PEACH)
        fields.pack(fill="x", pady=(0, 10))
        fields.columnconfigure(0, weight=4)
        fields.columnconfigure(1, weight=3)
        self._label(fields, "响铃时间", bg=PEACH, bold=True).grid(row=0, column=0, sticky="w")
        self._label(fields, "次数", bg=PEACH, bold=True).grid(row=0, column=1, sticky="w")
        self._entry(fields, self.time_value, 6).grid(row=1, column=0, sticky="w", pady=(4, 0))
        self._entry(fields, self.count_value, 3).grid(row=1, column=1, sticky="w", pady=(4, 0))
        self._label(form, "时间用 24 小时制。\n等待响铃时，请保持程序运行、电脑唤醒。",
                    9, INK, PEACH).pack(anchor="w", pady=(0, 7))

        actions = tk.Frame(form, bg=PEACH)
        actions.pack(anchor="w")
        self.save_button = self._button(actions, "添加闹钟", self._schedule, "ink")
        self.save_button.pack(side="left")
        self._button(actions, "立即试响", self._trial).pack(side="left", padx=(7, 0))
        self.cancel_edit_button = self._button(form, "放弃修改", self._cancel_edit)

        Illustration(form, "alarms", bg=PEACH).pack(side="bottom", fill="both", expand=True, pady=(5, 0))

    def _build_alarm_list(self, parent):
        actions = tk.Frame(parent, bg=WHITE)
        actions.pack(side="bottom", fill="x", pady=(9, 0))
        self.edit_button = self._button(actions, "修改选中", self._edit_selected)
        self.edit_button.pack(side="left")
        self.cancel_alarm_button = self._button(actions, "取消选中", self._cancel_selected)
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
            area, columns=("due", "target"), show="headings", style="Alarm.Treeview",
            selectmode="browse", height=3,
        )
        self.alarm_list.heading("due", text="响铃时间", anchor="w")
        self.alarm_list.heading("target", text="目标次数", anchor="center")
        self.alarm_list.column("due", width=165, minwidth=125)
        self.alarm_list.column("target", width=92, minwidth=75, stretch=False, anchor="center")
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

        body = tk.Frame(page, bg=PAPER)
        body.pack(fill="both", expand=True)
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

        bottom = tk.Frame(page, bg=PAPER)
        bottom.pack(fill="x", pady=(10, 0))
        self._button(bottom, "立即试响  →", lambda: self._trial(use_saved=True), "ink").pack(side="right")
        self._label(bottom, "站在镜头前，让双肩和双手都留在画面里。", 10, MUTED).pack(side="left", pady=3)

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
            Illustration(video, "move", bg=PREVIEW).pack(fill="both", expand=True, pady=(8, 4))
        self.preview = self._label(video, bg=PREVIEW, color=WHITE, anchor="center", justify="center")
        self.preview.pack(fill="both", expand=not self.demo, pady=(3, 0))

        card = self._panel(page, LILAC, padx=15, pady=13)
        card.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        self.challenge_source = tk.StringVar()
        self._label(card, size=10, color=MUTED, bg=LILAC,
                    textvariable=self.challenge_source).pack(anchor="w")
        DisplayText(card, "Let's move!", size=56, height=65, bg=LILAC, fg=INK).pack(fill="x")
        self.progress_text = tk.StringVar()
        self.progress_display = DisplayText(card, size=73, height=71, bg=LILAC, fg=ORANGE_DARK)
        self.progress_display.pack(fill="x")
        self.bar = tk.Canvas(card, height=17, bg=LILAC, highlightthickness=0)
        self.bar.pack(fill="x", pady=(2, 10))
        self.prompt = tk.StringVar()
        self._label(card, size=14, bg=LILAC, bold=True, textvariable=self.prompt,
                    wraplength=239).pack(anchor="w", pady=(0, 4))
        self._label(card, "按按钮模拟计数。" if self.demo
                    else "让双肩和双手入镜；动作到位后稍停。",
                    9, MUTED, LILAC, wraplength=234).pack(anchor="w", pady=(0, 6))

        actions = tk.Frame(card, bg=LILAC)
        actions.pack(side="bottom", fill="x", pady=(6, 0))
        self._button(actions, "手动停止", lambda: self._finish("stopped")).pack(side="left")
        if self.demo:
            self._button(actions, "模拟完成一次", self._simulate, "lime").pack(
                side="left", padx=(7, 0),
            )
        else:
            Illustration(card, "move", bg=LILAC).pack(fill="both", expand=True, pady=(3, 0))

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
        self.retry_button = self._button(actions, "重试释放摄像头", self._retry_cleanup)
        AccentMark(card, bg=WHITE, ink="#cc6c8c").pack(fill="both", expand=True, pady=(6, 0))

        artwork = tk.Frame(outer, bg=PINK)
        artwork.grid(row=0, column=1, sticky="nsew")
        Illustration(artwork, "sunrise", bg=PINK, fill=True).pack(fill="both", expand=True)
        footer = tk.Frame(artwork, bg=LIME, padx=12, pady=7)
        footer.pack(fill="x", side="bottom")
        self._label(footer, "本轮完成次数", size=10, bg=LIME).pack(side="left")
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
                f"{first.scheduled_at:%m月%d日}   ·   {first.target_count} 次动作"
                f"   ·   共 {len(alarms)} 条待响铃",
            )
            self.empty_alarms.place_forget()
        else:
            self.home_alarm.set("暂无待响铃闹钟")
            self.home_detail.set("在闹钟管理中设置响铃时间和动作次数。")
            self.empty_alarms.place(relx=0.5, rely=0.52, anchor="center")
        selected = self.alarm_list.selection()
        for row in self.alarm_list.get_children():
            self.alarm_list.delete(row)
        for i, alarm in enumerate(alarms):
            self.alarm_list.insert(
                "", "end", iid=alarm.alarm_id,
                values=(alarm.scheduled_at.strftime("%m月%d日  %H:%M"), f"{alarm.target_count} 次"),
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
        self.editing_alarm_id = alarm.alarm_id
        self.time_value.set(alarm.scheduled_at.strftime("%H:%M"))
        self.count_value.set(str(alarm.target_count))
        self.form_title.set("修改闹钟")
        self.save_button.configure(text="保存修改")
        self.cancel_edit_button.pack(anchor="w", pady=(9, 0))
        when = alarm.scheduled_at.strftime("%m月%d日 %H:%M")
        self.note.set(f"正在修改 {when} 的闹钟。")

    def _leave_edit_mode(self):
        self.editing_alarm_id = None
        self.form_title.set("新增闹钟")
        self.save_button.configure(text="添加闹钟")
        self.cancel_edit_button.pack_forget()
        self.note.set("")

    def _cancel_edit(self):
        self.time_value.set(self.settings.time_text)
        self.count_value.set(str(self.settings.target_count))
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
        alarm_id = self.editing_alarm_id
        try:
            updated = self.settings.schedule(
                self.time_value.get(), self.count_value.get(), datetime.now(), alarm_id,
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
        alarm = self._selected_alarm()
        if alarm is not None and self._save(self.settings.remove(alarm.alarm_id)):
            self.note.set("已取消选中的闹钟。")

    def _trial(self, use_saved=False):
        if use_saved:
            self._start(self.settings.target_count)
            return
        try:
            _, target = validate_alarm("00:00", self.count_value.get())
        except ValueError as error:
            self.note.set(str(error))
            return
        self._start(target)

    def _start(self, target, alarm=None):
        if self.session is not None and not self.session.can_leave:
            return
        self.photo = None
        text = "点击「模拟完成一次」推进计数" if self.demo else "正在等待摄像头画面…"
        self.preview.configure(image="", text=text)
        self.session = Challenge(self.factory, target, self.demo)
        self.shown_outcome = None
        self.challenge_source.set(
            alarm.scheduled_at.strftime("预定闹钟  %H:%M") if alarm is not None else "立即试响"
        )
        self.progress_text.set(f"0 / {target}")
        self.progress_display.set_text(self.progress_text.get())
        self.prompt.set("模拟模式已开启" if self.demo else self.session.prompt)
        self._select_page("challenge", locked=True)
        self.ringing = True
        self.note.set(self.sound.start())

    def _simulate(self):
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
        if session.outcome is None:
            self.progress_text.set(f"{session.count} / {session.target}")
            self.progress_display.set_text(self.progress_text.get())
            self.prompt.set("模拟计数" if self.demo else session.prompt)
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
