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
        today = AlarmSettings.schedule("22:06", "3", now)
        tomorrow = AlarmSettings.schedule("07:30", "5", now)
        self.assertEqual(today.scheduled_at, datetime(2026, 12, 9, 22, 6))
        self.assertEqual(tomorrow.scheduled_at, datetime(2026, 12, 10, 7, 30))
        self.assertFalse(today.is_due(now))
        self.assertTrue(today.is_due(today.scheduled_at))
        self.assertFalse(today.disarm().is_due(today.scheduled_at))

    def test_invalid_input(self):
        for time, count in (("24:10", "3"), ("08:61", "3"), ("08:00", "0"), ("08:00", "100")):
            with self.subTest(time=time, count=count):
                with self.assertRaises(ValueError):
                    validate_alarm(time, count)

    def test_save_load_and_corrupt_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SettingsStore(Path(directory) / "settings.json")
            saved = AlarmSettings.schedule("21:45", "3", datetime(2026, 12, 9, 21))
            store.save(saved)
            self.assertEqual(store.load(), (saved, ""))
            store.path.write_text("{broken", encoding="utf-8")
            settings, note = store.load()
            self.assertIsNone(settings.scheduled_at)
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
