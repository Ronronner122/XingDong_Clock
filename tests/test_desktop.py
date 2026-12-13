"""带图形桌面时执行。实际响铃用测试对象记录调用。"""

import os
import tempfile
import time
import tkinter as tk
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from xingdong.app import AlarmApp
from xingdong.settings import AlarmSettings, SettingsStore


class RecordedSound:
    def __init__(self):
        self.playing = False
        self.starts = 0
        self.stops = 0

    def start(self):
        self.playing = True
        self.starts += 1
        return ""

    def stop(self):
        self.playing = False
        self.stops += 1


@unittest.skipUnless(os.name == "nt" or os.getenv("DISPLAY"), "需要图形桌面")
class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = tk.Tk()
        self.store = SettingsStore(Path(self.directory.name) / "settings.json")
        self.sound = RecordedSound()
        self.app = AlarmApp(self.root, demo=True, store=self.store, sound=self.sound)

    def tearDown(self):
        try:
            self.app.close()
            self.wait_for(lambda: not self.root.winfo_exists(), timeout=3)
        except tk.TclError:
            pass
        self.directory.cleanup()

    def wait_for(self, condition, timeout=3):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.root.update()
            if condition():
                return
            time.sleep(0.01)
        self.fail("界面在等待时间内没有达到预期状态")

    def test_demo_stop_restart_and_complete(self):
        self.app._trial()
        self.wait_for(lambda: self.app.prompt.get() == "模拟计数")
        self.app._finish("stopped")
        self.wait_for(lambda: self.app.session.can_leave)
        self.assertFalse(self.sound.playing)
        self.assertEqual(self.app.result_title.get(), "已手动停止")

        self.app._show_settings()
        self.app._trial()
        self.wait_for(lambda: self.app.prompt.get() == "模拟计数")
        self.assertEqual(self.app.progress_text.get(), "0 / 3")
        for count in (1, 2):
            self.app._simulate()
            self.wait_for(lambda: self.app.progress_text.get() == f"{count} / 3")
            self.assertTrue(self.sound.playing)
        self.app._simulate()
        self.wait_for(lambda: self.app.session.can_leave)
        self.assertEqual(self.app.result_title.get(), "挑战完成")
        self.assertIn("3 / 3", self.app.result_detail.get())
        self.assertFalse(self.sound.playing)
        self.assertEqual((self.sound.starts, self.sound.stops), (2, 2))

    def test_due_schedule_is_consumed_once(self):
        due = datetime.now() + timedelta(seconds=0.3)
        self.assertTrue(self.app._save(AlarmSettings(due.strftime("%H:%M"), 1, due)))
        self.wait_for(lambda: self.app.prompt.get() == "模拟计数")
        self.assertIsNone(self.store.load()[0].scheduled_at)
        self.app._simulate()
        self.wait_for(lambda: self.app.session.can_leave)
        self.app._show_settings()
        self.assertEqual((self.sound.starts, self.sound.stops), (1, 1))
        self.assertIsNone(self.app.session)

    def test_supplied_counter_camera_error(self):
        from importlib.util import find_spec

        if not find_spec("mediapipe"):
            self.skipTest("需要安装 A 模块依赖")
        from xingdong.challenge import load_pose_counter

        self.app.demo = False
        self.app.factory = lambda: load_pose_counter(9999)
        self.app._trial()
        self.wait_for(lambda: self.app.session.can_leave, timeout=20)
        self.assertEqual(self.app.result_title.get(), "识别中断")
        self.assertIn("无法打开摄像头", self.app.result_detail.get())
        self.assertFalse(self.sound.playing)

    def test_supplied_counter_synthetic_round(self):
        from importlib.util import find_spec
        from types import SimpleNamespace
        from unittest.mock import patch

        if not find_spec("mediapipe"):
            self.skipTest("需要安装 A 模块依赖")

        import cv2
        import numpy as np
        from xingdong.challenge import load_pose_counter

        posture = "down"
        counter = load_pose_counter(0)

        class Capture:
            released = False

            def isOpened(self):
                return True

            def read(self):
                time.sleep(0.012)
                return True, np.zeros((240, 320, 3), dtype=np.uint8)

            def release(self):
                self.released = True

        class Landmarks:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def process(self, _):
                if posture == "missing":
                    return SimpleNamespace(pose_landmarks=None)
                points = [SimpleNamespace(y=0.5, visibility=1.0) for _ in range(33)]
                wrists = (counter.mp_pose.PoseLandmark.LEFT_WRIST, counter.mp_pose.PoseLandmark.RIGHT_WRIST)
                for wrist in wrists:
                    points[wrist.value].y = 0.25 if posture == "up" else 0.75
                return SimpleNamespace(pose_landmarks=SimpleNamespace(landmark=points))

        capture = Capture()
        self.app.demo = False
        self.app.factory = lambda: counter
        self.app.count_value.set("1")
        with (
            patch.object(cv2, "VideoCapture", return_value=capture),
            patch.object(counter.mp_pose, "Pose", return_value=Landmarks()),
            patch.object(counter.mp_drawing, "draw_landmarks"),
        ):
            self.app._trial()
            try:
                self.wait_for(lambda: self.app.prompt.get() == "请把双手举过肩")
                self.assertIsNotNone(self.app.photo)
                posture = "up"
                self.wait_for(lambda: self.app.prompt.get() == "请放下双手")
                self.assertEqual(self.app.progress_text.get(), "0 / 1")
                posture = "missing"
                self.wait_for(lambda: "识别暂停" in self.app.prompt.get())
                posture = "down"
                self.wait_for(lambda: self.app.prompt.get() == "请把双手举过肩")
                self.assertEqual(self.app.progress_text.get(), "0 / 1")
                posture = "up"
                self.wait_for(lambda: self.app.prompt.get() == "请放下双手")
                posture = "down"
                self.wait_for(lambda: self.app.session.can_leave)
                self.assertEqual(self.app.result_title.get(), "挑战完成")
                self.assertTrue(capture.released)
                self.assertFalse(self.sound.playing)
            finally:
                if not self.app.session.can_leave:
                    self.app._finish("stopped")
                    self.wait_for(lambda: self.app.session.can_leave)
