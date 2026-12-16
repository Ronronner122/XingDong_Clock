import json
import tempfile
import unittest
from concurrent.futures import Future
from datetime import datetime
from pathlib import Path

from xingdong.challenge import Challenge, DemoCounter, ERROR_TEXT
from xingdong.settings import AlarmSettings, SettingsStore, validate_alarm


def immediate(function):
    task = Future()
    try:
        task.set_result(function())
    except Exception as error:
        task.set_exception(error)
    return task


class AlarmSettingsTests(unittest.TestCase):
    def test_upcoming_alarm_and_next_day(self):
        now = datetime(2026, 12, 9, 22, 5)
        settings = AlarmSettings().schedule("22:06", "3", now).schedule("07:30", "5", now)
        today, tomorrow = settings.alarms
        self.assertEqual(today.scheduled_at, datetime(2026, 12, 9, 22, 6))
        self.assertEqual(tomorrow.scheduled_at, datetime(2026, 12, 10, 7, 30))
        self.assertIsNone(settings.next_due(now))
        self.assertEqual(settings.next_due(today.scheduled_at), today)
        self.assertIsNone(settings.remove(today.alarm_id).next_due(today.scheduled_at))

    def test_same_time_dispatch_and_edit_by_id(self):
        now = datetime(2026, 12, 9, 9)
        settings = AlarmSettings().schedule("09:01", "2", now).schedule("09:01", "4", now)
        first, second = settings.alarms
        self.assertEqual(settings.next_due(first.scheduled_at), first)
        self.assertEqual(settings.remove(first.alarm_id).next_due(first.scheduled_at), second)
        edited = settings.schedule("09:10", "6", now, first.alarm_id)
        self.assertEqual(edited.alarms[0].alarm_id, first.alarm_id)
        self.assertEqual(edited.alarms[0].target_count, 6)
        self.assertEqual(edited.alarms[1], second)
        self.assertEqual(edited.discard_expired(second.scheduled_at).alarms, (edited.alarms[0],))

    def test_v1_alarm_config_migrates(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SettingsStore(Path(directory) / "settings.json")
            previous = {
                "time_text": "07:30",
                "target_count": 5,
                "scheduled_at": "2026-12-10T07:30:00",
            }
            store.path.write_text(json.dumps(previous), encoding="utf-8")
            settings, note = store.load()
            self.assertEqual(note, "")
            self.assertEqual(len(settings.alarms), 1)
            self.assertEqual(settings.alarms[0].target_count, 5)
            self.assertEqual(settings.alarms[0].scheduled_at.isoformat(), previous["scheduled_at"])
            store.save(settings)
            self.assertEqual(store.load(), (settings, ""))

    def test_invalid_input(self):
        for time, count in (("24:10", "3"), ("08:61", "3"), ("08:00", "0"), ("08:00", "100")):
            with self.subTest(time=time, count=count):
                with self.assertRaises(ValueError):
                    validate_alarm(time, count)

    def test_save_load_and_corrupt_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SettingsStore(Path(directory) / "settings.json")
            now = datetime(2026, 12, 9, 21)
            saved = AlarmSettings().schedule("21:45", "3", now).schedule("22:00", "4", now)
            store.save(saved)
            self.assertEqual(store.load(), (saved, ""))
            store.path.write_text("{broken", encoding="utf-8")
            settings, note = store.load()
            self.assertEqual(settings.alarms, ())
            self.assertTrue(note)


class ChallengeTests(unittest.TestCase):
    def build_demo(self, counter):
        session = Challenge(lambda: counter, 3, demo=True, launch=immediate)
        session.tick()
        return session

    def test_only_completed_target_finishes_and_can_restart(self):
        counter = DemoCounter()
        session = self.build_demo(counter)
        for count in (1, 2):
            session.simulate_rep()
            session.tick()
            self.assertEqual(session.count, count)
            self.assertIsNone(session.outcome)
        session.simulate_rep()
        session.tick()
        self.assertEqual(session.outcome, "completed")
        session.tick()
        self.assertFalse(counter.running)
        self.assertTrue(session.can_leave)
        self.assertEqual(self.build_demo(DemoCounter()).count, 0)

    def test_stop_while_starting(self):
        scheduled = []

        def deferred(function):
            future = Future()
            scheduled.append((function, future))
            return future

        counter = DemoCounter()
        session = Challenge(lambda: counter, 3, demo=True, launch=deferred)
        session.finish("stopped")
        session.tick()
        self.assertEqual(len(scheduled), 1)
        self.assertFalse(session.can_leave)
        start, ready = scheduled.pop()
        ready.set_result(start())
        session.tick()
        self.assertTrue(counter.running)
        stop, released = scheduled.pop()
        released.set_result(stop())
        session.tick()
        self.assertTrue(session.can_leave)
        self.assertFalse(counter.running)

    def test_error_cleans_up_and_reports(self):
        class CameraFailure(DemoCounter):
            def get_result(self):
                return {**super().get_result(), "error": "CAMERA_OPEN_FAILED", "running": False}

        session = Challenge(CameraFailure, 3, launch=immediate)
        session.tick()
        self.assertEqual(session.outcome, "error")
        self.assertEqual(session.error, ERROR_TEXT["CAMERA_OPEN_FAILED"])
        session.tick()
        self.assertTrue(session.can_leave)

    def test_stop_timeout_blocks_next_round_until_retry(self):
        class DelayedRelease(DemoCounter):
            def __init__(self):
                self.attempts = 0

            def stop(self):
                self.attempts += 1
                if self.attempts == 1:
                    return False
                return super().stop()

        counter = DelayedRelease()
        session = self.build_demo(counter)
        session.finish("stopped")
        session.tick()
        self.assertTrue(session.cleanup_error)
        self.assertFalse(session.can_leave)
        session.retry_cleanup()
        session.tick()
        self.assertTrue(session.can_leave)

    def test_import_failure_is_visible_and_does_not_hold_camera(self):
        def missing_dependency():
            raise ImportError("mediapipe")

        session = Challenge(missing_dependency, 3, launch=immediate)
        session.tick()
        self.assertEqual(session.outcome, "error")
        self.assertIn("mediapipe", session.error)
        self.assertTrue(session.can_leave)


class ModeTests(unittest.TestCase):
    def test_legacy_list_and_saved_modes(self):
        from xingdong.settings import POSE, DIGITS, PICTURE

        with tempfile.TemporaryDirectory() as folder:
            store = SettingsStore(Path(folder) / "clock.json")
            store.path.write_text(json.dumps({
                "time_text": "06:00", "target_count": 3,
                "alarms": [{"alarm_id": "old", "scheduled_at": "2030-12-25T06:00:00",
                            "target_count": 2}],
            }), encoding="utf-8")
            saved, message = store.load()
            self.assertFalse(message)
            self.assertEqual(saved.alarms[0].challenge_mode, POSE)
            now = datetime(2030, 12, 24)
            saved = saved.schedule("06:30", "", now, challenge_mode=DIGITS)
            saved = saved.schedule("06:40", "", now, challenge_mode=PICTURE)
            store.save(saved)
            self.assertEqual(store.load(), (saved, ""))
            self.assertEqual([item.challenge_mode for item in saved.alarms], [POSE, DIGITS, PICTURE])
            edited = saved.schedule("07:00", "", now, "old", DIGITS)
            self.assertEqual(edited.alarms[0].challenge_mode, DIGITS)
            self.assertEqual(edited.alarms[1:], saved.alarms[1:])
            self.assertNotIn("sequence", json.loads(store.path.read_text())["alarms"][1])

    def test_new_six_digit_sequence_per_session(self):
        from unittest.mock import patch
        from xingdong.gesture_tasks import GestureTask, make_sequence

        for _ in range(40):
            seq = make_sequence()
            self.assertEqual(len(seq), 6)
            self.assertTrue(all(type(d) is int and 0 <= d <= 9 for d in seq))
        with patch("xingdong.gesture_tasks.random.randrange", side_effect=[0]*6+[9]*6):
            self.assertEqual(GestureTask().sequence, (0,)*6)
            self.assertEqual(GestureTask().sequence, (9,)*6)
        for bad in [[1, 2], [10]*6, [-1]*6, [True]*6]:
            with self.assertRaises(ValueError):
                GestureTask(sequence=bad)

    def test_repeat_requires_new_event_and_release(self):
        from xingdong.gesture_tasks import GestureTask
        from gesture_recognition.gesture_recognizer import Stability, UNKNOWN

        task = GestureTask(sequence=[4, 4, 0, 9, 4, 4])
        stable = Stability()

        def give(digit, frames, expected, no_hand=False):
            for _ in range(frames):
                task.consume(stable.update(digit), no_hand)
            self.assertEqual(task.current_index, expected)

        give(9, 5, 0)
        give(4, 4, 0)
        give(4, 50, 1)
        give(2, 5, 1)
        give(4, 5, 1)
        give(UNKNOWN, 5, 1)  # 手还在，不能作为已移开
        give(UNKNOWN, 4, 1, True)
        give(4, 5, 1)
        self.assertIn("移开", task.prompt)
        give(UNKNOWN, 5, 1, True)
        give(4, 5, 2)
        give(0, 5, 3)
        give(7, 5, 3)
        give(9, 5, 4)
        give(4, 5, 5)
        give(UNKNOWN, 5, 5, True)
        give(4, 5, 6)
        give(4, 5, 6)
        self.assertTrue(task.complete)

    def test_card_library_and_stable_labels(self):
        from xingdong.gesture_tasks import GestureTask, load_cards, LABELS, HAND_NAMES
        from gesture_recognition.gesture_recognizer import Result, UNKNOWN

        cards = load_cards()
        self.assertEqual({card.label for card in cards}, set(LABELS.values()))
        for digit, card in enumerate(cards):
            self.assertEqual(card.name, HAND_NAMES[digit])
            self.assertEqual(card.image.stem, LABELS[digit])
            task = GestureTask(card=card)
            task.consume(Result(digit, UNKNOWN, 4, "ok"))
            task.consume(Result(UNKNOWN, UNKNOWN, 0, "lost"), True)
            wrong = (digit + 1) % 10
            task.consume(Result(wrong, wrong, 5, "ok"))
            self.assertFalse(task.complete)
            task.consume(Result(digit, digit, 5, "ok"))
            self.assertTrue(task.complete)

    def test_missing_empty_broken_or_unsupported_library(self):
        from xingdong.gesture_tasks import load_cards

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "gestures.json"
            with self.assertRaises(ValueError):
                load_cards(path)
            row = dict(id="one", name="双拳", label="digit_0", image="missing.png")
            (path.parent / "bad.png").write_bytes(b"broken")
            for data, text in [
                ([], "为空"), ([dict(row, label="")], "label"),
                ([dict(row, label="unknown")], "不支持"), ([row], "丢失"),
                ([dict(row, image="bad.png")], "损坏"),
                ([dict(row, image="../out.png")], "路径"),
            ]:
                path.write_text(json.dumps(data), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, text):
                    load_cards(path)

    def test_card_unchanged_and_next_round(self):
        from unittest.mock import Mock
        from xingdong.gesture_tasks import load_cards
        from xingdong.challenge import DemoGesture
        from xingdong.settings import PICTURE

        cards = load_cards()
        picker = Mock(side_effect=cards[:2])
        for digit in (0, 1):
            session = Challenge(DemoGesture, 3, True, immediate, mode=PICTURE, card_picker=picker)
            session.tick()
            session.simulate_digit(9)
            self.assertIsNone(session.outcome)
            self.assertEqual(session.task.card, cards[digit])
            session.simulate_digit(digit)
            self.assertEqual(session.outcome, "completed")
            session.tick()
            self.assertTrue(session.can_leave)
        self.assertEqual(picker.call_count, 2)

    def test_bad_library_never_starts_camera(self):
        from unittest.mock import Mock
        from xingdong.settings import PICTURE

        factory = Mock()
        session = Challenge(factory, 1, mode=PICTURE, card_picker=Mock(side_effect=ValueError("无图")))
        self.assertEqual((session.outcome, session.error), ("error", "无图"))
        self.assertTrue(session.can_leave)
        factory.assert_not_called()

    def test_error_and_bad_frames_do_not_unlock(self):
        from xingdong.challenge import DemoGesture
        from xingdong.settings import DIGITS

        for problem in ["CAMERA_READ_FAILED", "CAMERA_OPEN_FAILED", "bad data"]:
            class Broken(DemoGesture):
                def get_result(self):
                    if problem == "bad data":
                        return None
                    return dict(error=problem, digit=0, stable=True, event_id=1)

            session = Challenge(Broken, 1, mode=DIGITS, launch=immediate)
            session.tick()
            self.assertEqual(session.count, 0)
            self.assertEqual(session.outcome, "error")
            session.tick()
            self.assertTrue(session.can_leave)


class StreamTests(unittest.TestCase):
    """使用真实的 preview、分类器与时序逻辑。测试时只替换物理设备和模型。"""

    def test_camera_failure_and_release(self):
        from unittest.mock import Mock
        from xingdong.gesture_stream import GestureStream

        for opened in (False, True):
            cv, factory = Mock(), Mock()
            camera = cv.VideoCapture.return_value
            camera.isOpened.return_value = opened
            camera.read.return_value = False, None
            stream = GestureStream(3, cv=cv, factory=factory)
            stream.start()
            stream.worker.join(5)
            self.assertTrue(stream.stop())
            self.assertIn("读取失败" if opened else "启动失败", stream.get_result()["error"])
            cv.VideoCapture.assert_called_once_with(3)
            camera.release.assert_called_once()
            if opened:
                factory.return_value.close.assert_called_once()
            else:
                factory.assert_not_called()

    def test_only_one_copy_of_each_camera_event(self):
        from xingdong.gesture_stream import GestureStream, PreviewBackend

        stream = GestureStream()
        backend = PreviewBackend(None, stream)
        for n in range(5):
            stream.latest = (n, False)
            backend.imshow("window", object())
        self.assertEqual(stream.get_result()["events"], tuple((n, False) for n in range(5)))
        self.assertEqual(stream.get_result()["events"], ())

    def test_real_mediapipe_hands_blank(self):
        import numpy as np
        from gesture_recognition.gesture_recognizer import GestureRecognizer, UNKNOWN

        reader = GestureRecognizer()
        try:
            result = reader.process(np.zeros((240, 320, 3), dtype=np.uint8), mirrored=True)
            self.assertEqual(result.stable, UNKNOWN)
            self.assertFalse(reader.hands)
        finally:
            reader.close()
