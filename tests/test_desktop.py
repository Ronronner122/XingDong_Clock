"""带图形桌面时执行。实际响铃用测试对象记录调用。"""

import gc
import os
import tempfile
import time
import tkinter as tk
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from xingdong.app import AlarmApp
from xingdong.settings import AlarmSettings, ScheduledAlarm, SettingsStore


class RecordedSound:
    def __init__(self):
        self.playing = False
        self.starts = 0
        self.stops = 0
        self.tones = []

    def start(self, ringtone):
        self.tones.append(ringtone)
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
        # 保证上一轮 Tk 对象在主线程回收。
        del self.app, self.root
        gc.collect()

    def wait_for(self, condition, timeout=3):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.root.update()
            if condition():
                return
            time.sleep(0.01)
        self.fail("界面在等待时间内没有达到预期状态")

    def test_save_and_edit_individual_tones(self):
        app = self.app
        app._show_settings()
        for label in ("雷达", "海边"):
            app.tone_menu.set(label)
            app.save_button.invoke()
        first, second = self.store.load()[0].alarms
        self.assertEqual((first.ringtone, second.ringtone), ("radar", "seaside"))
        self.assertEqual(app.alarm_list.set(first.alarm_id, "ringtone"), "雷达")
        app.alarm_list.selection_set(first.alarm_id)
        app._edit_selected()
        self.assertEqual(app.tone_menu.get(), "雷达")
        app.tone_menu.set("煎茶")
        app._cancel_edit()
        self.assertEqual(app.tone_menu.get(), "海边")
        app._edit_selected()
        app.tone_menu.set("缓慢上升")
        app.save_button.invoke()
        loaded, note = self.store.load()
        self.assertEqual(note, "")
        self.assertEqual(loaded.ringtone, "slow_rise")
        self.assertEqual(loaded.alarms[0].ringtone, "slow_rise")
        self.assertEqual(loaded.alarms[1], second)

    def test_preview_only_and_navigation(self):
        app = self.app
        app._show_settings()
        app.tone_menu.set("海边")
        app.listen_button.invoke()
        self.assertIsNone(app.session)
        self.assertFalse(app.ringing)
        self.assertEqual(self.sound.tones, ["seaside"])
        app.listen_button.invoke()
        self.assertFalse(self.sound.playing)
        app.listen_button.invoke()
        app.tone_menu.set("雷达")
        app.tone_menu.event_generate("<<ComboboxSelected>>")
        self.assertFalse(self.sound.playing)
        app.listen_button.invoke()
        app._open_navigation("home")
        self.assertFalse(self.sound.playing)
        self.assertIsNone(app.preview_after)
        self.assertFalse(self.store.path.exists())

    def test_preview_timeout_and_close(self):
        from unittest.mock import patch

        app = self.app
        app._show_settings()
        with patch.object(self.root, "after", wraps=self.root.after) as timer:
            app.listen_button.invoke()
            timer.assert_called_once_with(8000, app._stop_preview)
        self.wait_for(lambda: app.preview_after is None, timeout=10)
        self.assertFalse(self.sound.playing)
        app.listen_button.invoke()
        app.close()
        self.assertFalse(self.sound.playing)
        self.assertIsNone(app.preview_after)

    def test_due_alarm_preempts_preview(self):
        app = self.app
        app._show_settings()
        alarm = ScheduledAlarm("a", datetime.now(), 1, ringtone="radar")
        app._save(AlarmSettings(alarms=(alarm,)))
        app.tone_menu.set("煎茶")
        app.listen_button.invoke()
        self.wait_for(lambda: app.ringing)
        self.assertIsNone(app.preview_after)
        self.assertEqual(self.sound.tones, ["sencha", "radar"])
        app._stop_preview()
        self.assertTrue(self.sound.playing)
        app._finish("stopped")
        self.wait_for(lambda: app.session.can_leave)
        self.assertFalse(self.sound.playing)

    def test_trial_tone_from_form_or_last_saved(self):
        app = self.app
        app._show_settings()
        app.tone_menu.set("海边")
        app.save_button.invoke()
        app.tone_menu.set("雷达")
        for use_saved, expected in [(False, "radar"), (True, "seaside")]:
            app._trial(use_saved=use_saved)
            self.assertEqual(self.sound.tones[-1], expected)
            app._finish("stopped")
            self.wait_for(lambda: app.session.can_leave)
            app._show_settings()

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

    def test_navigation_and_challenge_lock(self):
        def top_page():
            return self.app.body.winfo_children()[-1]

        self.assertIs(top_page(), self.app.pages["home"])
        for key in ("alarms", "guide", "home"):
            self.app.nav_buttons[key].invoke()
            self.assertIs(top_page(), self.app.pages[key])

        self.app._trial()
        self.wait_for(lambda: self.app.prompt.get() == "模拟计数")
        self.assertIs(top_page(), self.app.pages["challenge"])
        self.app.nav_buttons["home"].invoke()
        self.assertIs(top_page(), self.app.pages["challenge"])
        self.app._finish("stopped")
        self.wait_for(lambda: self.app.session.can_leave)
        self.assertIs(top_page(), self.app.pages["result"])
        self.app.nav_buttons["home"].invoke()
        self.assertIs(top_page(), self.app.pages["home"])

    def test_due_schedule_is_consumed_once(self):
        due = datetime.now() + timedelta(seconds=0.3)
        alarm = ScheduledAlarm("alarm", due, 1)
        self.assertTrue(self.app._save(AlarmSettings(alarms=(alarm,))))
        self.wait_for(lambda: self.app.prompt.get() == "模拟计数")
        self.assertEqual(self.store.load()[0].alarms, ())
        self.app._simulate()
        self.wait_for(lambda: self.app.session.can_leave)
        self.app._show_settings()
        self.assertEqual((self.sound.starts, self.sound.stops), (1, 1))
        self.assertIsNone(self.app.session)

    def test_two_due_alarms_wait_for_their_turn(self):
        due = datetime.now() + timedelta(seconds=0.3)
        first = ScheduledAlarm("first", due, 1)
        second = ScheduledAlarm("second", due, 2)
        self.assertTrue(self.app._save(AlarmSettings(alarms=(first, second))))
        self.wait_for(lambda: self.app.prompt.get() == "模拟计数")
        first_session = self.app.session
        self.assertEqual(first_session.target, 1)
        self.assertEqual(self.store.load()[0].alarms, (second,))
        # 在同一轮响铃期间持续跑界面循环，等待中的闹钟应只排队。
        deadline = time.monotonic() + 0.3
        while time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.01)
        self.assertEqual(self.sound.starts, 1)
        self.assertIs(self.app.session, first_session)

        self.app._simulate()
        self.wait_for(lambda: self.app.session is not first_session and self.app.prompt.get() == "模拟计数")
        self.assertTrue(first_session.can_leave)
        self.assertEqual(self.app.progress_text.get(), "0 / 2")
        self.assertEqual(self.store.load()[0].alarms, ())
        self.app._simulate()
        self.wait_for(lambda: self.app.progress_text.get() == "1 / 2")
        self.assertTrue(self.sound.playing)
        self.app._simulate()
        self.wait_for(lambda: self.app.session.can_leave)
        self.assertEqual((self.sound.starts, self.sound.stops), (2, 2))

    def test_form_add_edit_and_cancel_selected_alarm(self):
        self.app.time_value.set("07:10")
        self.app._schedule()
        self.app.time_value.set("07:20")
        self.app.count_value.set("5")
        self.app._schedule()
        first, second = self.app.settings.alarms
        self.assertEqual(len(self.app.alarm_list.get_children()), 2)

        self.app.alarm_list.selection_set(first.alarm_id)
        self.app._edit_selected()
        self.assertEqual(self.app.time_value.get(), "07:10")
        self.app.count_value.set("2")
        self.app._schedule()
        self.assertEqual(self.app.settings.alarms[0].alarm_id, first.alarm_id)
        self.assertEqual(self.app.settings.alarms[0].target_count, 2)
        self.assertEqual(self.app.settings.alarms[1], second)

        self.app.alarm_list.selection_set(second.alarm_id)
        self.app._cancel_selected()
        self.assertEqual(self.app.alarm_list.get_children(), (first.alarm_id,))
        self.assertEqual(self.store.load()[0].alarms, self.app.settings.alarms)

    def test_supplied_counter_camera_error(self):
        from importlib.util import find_spec

        if not find_spec("mediapipe"):
            self.skipTest("需要安装 MediaPipe 及相关依赖")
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
            self.skipTest("需要安装 MediaPipe 及相关依赖")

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

    def test_choose_mode_save_edit_and_restore(self):
        from xingdong.settings import POSE, DIGITS, PICTURE

        app = self.app
        app._show_settings()
        for mode in [POSE, DIGITS, PICTURE]:
            app.mode_buttons[mode].invoke()
            app.save_button.invoke()
        saved = self.store.load()[0]
        self.assertEqual([x.challenge_mode for x in saved.alarms], [POSE, DIGITS, PICTURE])
        app.alarm_list.selection_set(saved.alarms[1].alarm_id)
        app.edit_button.configure(state="normal")
        app.edit_button.invoke()
        self.assertEqual(app.challenge_mode.get(), DIGITS)
        app.mode_buttons[PICTURE].invoke()
        app.save_button.invoke()
        self.assertEqual(self.store.load()[0].alarms[1].challenge_mode, PICTURE)
        app._trial(use_saved=True)
        self.wait_for(lambda: app.session.task is not None and app.session._counter is not None)
        self.assertEqual(app.session.mode, PICTURE)
        app.stop_button.invoke()
        self.wait_for(lambda: app.session.can_leave)
        self.assertFalse(self.sound.playing)

    def test_six_digits_repeat_and_result(self):
        from unittest.mock import patch
        from xingdong.settings import DIGITS

        app = self.app
        app._set_mode(DIGITS)
        with patch("xingdong.gesture_tasks.make_sequence", return_value=(4, 4, 0, 9, 4, 4)):
            app._trial()
        self.wait_for(lambda: app.session._counter is not None)
        self.assertEqual([str(t.cget("text")) for t in app.digit_tiles], list("440944"))
        self.assertEqual(str(app.nav_buttons["home"]["state"]), "disabled")
        app._demo_digit(5)
        self.assertEqual(app.session.count, 0)
        for index, digit in enumerate((4, 4, 0, 9, 4, 4)):
            self.assertTrue(self.sound.playing)
            if index in (1, 5):
                app._demo_digit(digit)
                self.assertEqual(app.session.count, index)
                app._demo_digit(None)
            app._demo_digit(digit)
            self.assertEqual(app.session.count, index + 1)
        self.wait_for(lambda: app.session.can_leave)
        self.assertEqual(self.sound.stops, 1)
        self.assertEqual(app.result_reps.get(), "6 / 6")
        self.assertEqual(app.result_title.get(), "挑战完成")

    def test_picture_wrong_answer_then_correct_and_reopen(self):
        from xingdong.settings import PICTURE

        app = self.app
        app._set_mode(PICTURE)
        app._trial()
        self.wait_for(lambda: app.session._counter is not None)
        card = app.session.task.card
        self.assertIsNotNone(app.card_photo)
        self.assertIn(card.name, app.prompt.get())
        digit = int(card.label[-1])
        app._demo_digit((digit + 1) % 10)
        self.assertTrue(self.sound.playing)
        self.assertEqual(app.session.count, 0)
        app._demo_digit(digit)
        self.wait_for(lambda: app.session.can_leave)
        self.assertFalse(self.sound.playing)
        self.assertIn(card.name, app.result_detail.get())
        app._show_settings()
        app._trial()
        self.wait_for(lambda: app.session._counter is not None)
        self.assertEqual(app.session.count, 0)
        app.stop_button.invoke()
        self.wait_for(lambda: app.session.can_leave)
        self.assertEqual((self.sound.starts, self.sound.stops), (2, 2))

    def test_two_modes_due_together(self):
        from xingdong.settings import DIGITS, PICTURE

        app = self.app
        due = datetime.now() + timedelta(seconds=.2)
        alarms = (ScheduledAlarm("one", due, 3, DIGITS, "sencha"),
                  ScheduledAlarm("two", due, 3, PICTURE, "radar"))
        app._save(AlarmSettings(alarms=alarms))
        self.wait_for(lambda: app.session and app.session._counter is not None)
        first = app.session
        self.assertEqual(first.mode, DIGITS)
        app.stop_button.invoke()
        self.wait_for(lambda: app.session is not first and app.session._counter is not None)
        self.assertTrue(first.can_leave)
        self.assertEqual(app.session.mode, PICTURE)
        self.assertEqual(self.sound.tones, ["sencha", "radar"])
        app.stop_button.invoke()
        self.wait_for(lambda: app.session.can_leave)
        self.assertEqual((self.sound.starts, self.sound.stops), (2, 2))
        self.assertEqual(self.store.load()[0].alarms, ())

    def test_gesture_load_error_silences_and_unlocks(self):
        from xingdong.settings import DIGITS

        def missing():
            raise ImportError("gesture_recognition")

        app = self.app
        app.gesture_factory = missing
        app._set_mode(DIGITS)
        app._trial()
        self.wait_for(lambda: app.session.can_leave)
        self.assertEqual(app.result_title.get(), "识别中断")
        self.assertIn("gesture_recognition", app.result_detail.get())
        self.assertFalse(self.sound.playing)
        self.assertEqual(str(app.return_button["state"]), "normal")

    def test_real_gesture_pipeline_with_synthetic_inputs(self):
        import cv2
        import numpy as np
        from types import SimpleNamespace
        from unittest.mock import patch, Mock
        from gesture_recognition.test_gesture_recognizer import hand
        from gesture_recognition.gesture_recognizer import GestureRecognizer, Stability
        from xingdong.gesture_stream import GestureStream
        from xingdong.settings import DIGITS, PICTURE

        app = self.app
        app.demo = False
        current = None

        def sample(_):
            # 生成归一化模型输出，经识别器的 decode、classify 和 Stability 返回数字。
            hands, labels = [], []
            if current is not None:
                points = [SimpleNamespace(x=x/320, y=y/320, z=z/320)
                          for x, y, z in hand(current).points]
                hands = [SimpleNamespace(landmark=points)]
                labels = [SimpleNamespace(classification=[SimpleNamespace(label="Left", score=.98)])]
            return SimpleNamespace(multi_hand_landmarks=hands, multi_handedness=labels)

        def frame():
            time.sleep(.012)
            return True, np.zeros((320, 320, 3), dtype=np.uint8)

        for mode in (DIGITS, PICTURE):
            reader = GestureRecognizer.__new__(GestureRecognizer)
            reader.model = Mock()
            reader.model.process.side_effect = sample
            reader.filter = Stability()
            reader._resources = None
            camera = Mock()
            camera.isOpened.return_value = True
            camera.read.side_effect = frame
            app.gesture_factory = lambda: GestureStream(2, factory=lambda: reader)
            app._show_settings()
            app._set_mode(mode)
            current = None
            with patch.object(cv2, "VideoCapture", return_value=camera) as capture, patch(
                "xingdong.gesture_tasks.make_sequence", return_value=(4, 4, 0, 9, 4, 4)
            ), patch.object(cv2, "imshow") as extra_window:
                app._trial()
                self.wait_for(lambda: app.photo is not None)
                task = app.session.task
                targets = task.sequence if mode == DIGITS else (int(task.card.label[-1]),)
                current = (targets[0] + 1) % 10
                self.wait_for(lambda: task.seen == current)
                self.assertTrue(self.sound.playing)
                self.assertEqual(task.current_index, 0)
                for i, digit in enumerate(targets):
                    if i and digit == targets[i-1]:
                        self.assertTrue(task.need_release)
                        current = None
                        self.wait_for(lambda: not task.need_release)
                    current = digit
                    self.wait_for(lambda: task.current_index == i + 1)
                self.wait_for(lambda: app.session.can_leave)
                self.assertEqual(app.result_title.get(), "挑战完成")
                self.assertFalse(self.sound.playing)
                capture.assert_called_once_with(2)
                extra_window.assert_not_called()
                camera.release.assert_called_once()
                reader.model.close.assert_called_once()


    def test_guide_and_image_failure(self):
        from unittest.mock import patch
        from xingdong.settings import PICTURE

        app = self.app
        app._open_navigation("guide")
        app.guide_buttons[1].invoke()
        self.assertEqual(len(app.guide_photos), 10)
        self.assertIs(app.guides[1].master.winfo_children()[-1], app.guides[1])
        app._show_settings()
        app._set_mode(PICTURE)
        with patch("xingdong.gesture_tasks.load_cards", side_effect=ValueError("图片库为空")):
            app._trial()
        self.assertIn("图片库为空", app.result_detail.get())
        self.assertTrue(app.session.can_leave)
        self.assertFalse(self.sound.playing)

    def test_close_during_gesture(self):
        from xingdong.settings import DIGITS

        self.app._set_mode(DIGITS)
        self.app._trial()
        self.wait_for(lambda: self.app.session._counter is not None)
        session = self.app.session
        self.app.close()
        self.wait_for(lambda: session.can_leave)
        self.assertFalse(self.sound.playing)
        self.assertEqual(self.sound.stops, 1)

    def test_two_hand_guide_and_love(self):
        app = self.app
        app._open_navigation("guide")
        app.guide_buttons[2].invoke()
        self.assertEqual(len(app.gallery), 12)
        for button, _, _ in app.gallery.values():
            button.invoke()
            self.assertIsNotNone(app.guide_image.source)
        app.love_button.invoke()
        self.wait_for(lambda: app.session.two_progress is not None)
        for index, letter in enumerate("love"):
            self.assertEqual(app.session.two_progress.target, "letter_" + letter)
            self.assertEqual(app.displayed_step, index)
            self.assertTrue(self.sound.playing)
            self.assertEqual(self.sound.stops, 0)
            app.simulate_button.invoke()
            self.wait_for(lambda: app.session.count == index + 1)
        self.wait_for(lambda: app.session.can_leave)
        self.assertEqual(app.session.outcome, "completed")
        self.assertEqual(self.sound.stops, 1)
        self.assertEqual(app.result_reps.get(), "4 / 4")

    def test_two_hand_schedule_and_cancel(self):
        from xingdong.settings import TWO_HAND
        from xingdong.two_hand_stream import DemoTwoHands

        app = self.app
        app._show_settings()
        app.mode_buttons[TWO_HAND].invoke()
        app.tone_menu.set("雷达")
        app.save_button.invoke()
        alarm = self.store.load()[0].alarms[0]
        self.assertEqual(alarm.challenge_mode, TWO_HAND)
        app.alarm_list.selection_set(alarm.alarm_id)
        app._edit_selected()
        self.assertEqual(app.challenge_mode.get(), TWO_HAND)
        app._cancel_edit()
        calls = []

        def factory(mode):
            calls.append(mode)
            return DemoTwoHands("heart")

        app.two_hand_factory = factory
        due = datetime.now() - timedelta(seconds=1)
        pair = tuple(ScheduledAlarm(str(i), due, 3, TWO_HAND, alarm.ringtone) for i in range(2))
        app._save(AlarmSettings(alarms=pair))
        self.wait_for(lambda: app.session and app.session.two_progress is not None)
        first = app.session
        self.assertEqual(first.target, 1)
        app.simulate_button.invoke()
        self.wait_for(lambda: app.session is not first and app.session.two_progress is not None)
        self.assertTrue(first.can_leave)
        self.assertEqual(first.outcome, "completed")
        self.assertEqual(app.session.two_progress.hold, 0)
        self.assertTrue(self.sound.playing)
        app.stop_button.invoke()
        self.wait_for(lambda: app.session.can_leave)
        self.assertEqual(app.session.outcome, "stopped")
        self.assertEqual(self.sound.tones, ["radar", "radar"])
        self.assertEqual(self.sound.stops, 2)
        self.assertEqual(calls, ["random", "random"])
        self.assertEqual(self.store.load()[0].alarms, ())

    def test_two_hand_camera_error_and_retry(self):
        from unittest.mock import Mock
        from xingdong.two_hand_stream import DemoTwoHands
        from xingdong.settings import TWO_HAND

        app = self.app
        failed = Mock()
        failed.get_result.return_value = {"error": "CAMERA_READ_FAILED"}
        app.two_hand_factory = Mock(side_effect=[failed, DemoTwoHands("heart")])
        app._start(1, mode=TWO_HAND, hand_mode="heart")
        self.wait_for(lambda: app.session.can_leave)
        self.assertEqual(app.session.outcome, "error")
        self.assertIn("摄像头画面已中断", app.result_detail.get())
        self.assertFalse(self.sound.playing)
        failed.stop.assert_called_once()
        app.try_again.invoke()
        self.wait_for(lambda: app.session.two_progress is not None)
        self.assertEqual(app.session.two_progress.target, "heart")
        self.assertTrue(self.sound.playing)
        app.stop_button.invoke()
        self.wait_for(lambda: app.session.can_leave)
        self.assertEqual(self.sound.stops, 2)
