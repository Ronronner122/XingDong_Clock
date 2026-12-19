"""不占用物理摄像头的双手接入测试。"""

import os
from datetime import datetime
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

from two_hand_recognition.challenge import Challenge
from two_hand_recognition.overlay import draw_hands, RED, GREEN
from xingdong.settings import AlarmSettings, SettingsStore, TWO_HAND, load_app_settings, settings_path
from xingdong.two_hand_stream import TwoHandStream


class IntegrationTests(TestCase):
    def test_read_old_settings_once(self):
        with TemporaryDirectory() as folder, patch.dict(os.environ, LOCALAPPDATA=folder):
            old = SettingsStore(settings_path(False, legacy=True))
            previous = AlarmSettings().schedule("11:12", "4", datetime.now(), ringtone="seaside")
            old.save(previous)
            store, settings, note = load_app_settings(False)
            self.assertEqual((settings, note), (previous, ""))
            new = settings.schedule("11:14", "", datetime.now(), challenge_mode=TWO_HAND)
            store.save(new)
            self.assertEqual(load_app_settings(False)[1], new)
            self.assertEqual(old.load()[0], previous)
            self.assertEqual(load_app_settings(True)[1], AlarmSettings())

    @patch("cv2.VideoCapture")
    @patch("two_hand_recognition.challenge.TwoHandSession")
    def test_first_image_before_mirrored_frame(self, create, capture):
        session, camera = create.return_value, capture.return_value
        game = Challenge("heart")
        session.progress = game.progress
        left = np.tile([10, 20], (21, 1))
        left[4] = [40, 20]
        session.hands = [left + [55, 0], left]
        done = [game.update("heart", t) for t in (0, .3, .6, .9, 1.2)][-1]
        session.process.return_value = done
        ready = Event()
        camera.isOpened.side_effect = lambda: ready.set() or True
        frame = np.zeros((48, 110, 3), dtype=np.uint8)
        frame[:, 0] = 65
        camera.read.return_value = True, frame
        stream = TwoHandStream(2)
        stream.start()
        try:
            self.assertTrue(ready.wait(3))
            self.assertEqual(stream.get_result()["progress"].target, "heart")
            camera.read.assert_not_called()
            stream.displayed(0)
            stream.worker.join(3)
            self.assertTrue(stream.get_result()["progress"].completed)
        finally:
            self.assertTrue(stream.stop())
        capture.assert_called_once_with(2)
        create.assert_called_once_with(mode="random", love_probability=.1)
        np.testing.assert_array_equal(session.process.call_args.args[0], frame[:, ::-1])
        preview = stream.get_result()["frame"]
        np.testing.assert_array_equal(preview[20, 25], RED)
        np.testing.assert_array_equal(preview[20, 80], GREEN)
        np.testing.assert_array_equal(preview[20, 40], (255, 255, 255))
        camera.release.assert_called_once()
        session.close.assert_called_once()

    def test_overlay_handles_missing_and_partial_detections(self):
        frame = np.zeros((80, 160, 3), dtype=np.uint8)
        draw_hands(frame, [])
        draw_hands(frame, [np.full((21, 2), np.nan), np.zeros((19, 2))])
        self.assertFalse(frame.any())
        hand = np.tile([10, 20], (21, 1))
        hand[4] = [40, 20]
        draw_hands(frame, [hand])
        np.testing.assert_array_equal(frame[20, 25], RED)
        self.assertFalse(frame[:, 80:].any())

    def test_device_errors_and_cleanup(self):
        for opened, error in ((False, "CAMERA_OPEN_FAILED"), (True, "CAMERA_READ_FAILED")):
            session = Mock(progress=Challenge("love").progress)
            camera = Mock()
            ready = Event()
            camera.isOpened.side_effect = lambda: ready.set() or opened
            camera.read.return_value = (False, None)
            with patch("cv2.VideoCapture", return_value=camera), patch(
                "two_hand_recognition.challenge.TwoHandSession", return_value=session
            ):
                stream = TwoHandStream()
                stream.start()
                self.assertTrue(ready.wait(3))
                stream.displayed(0)
                stream.worker.join(3)
                self.assertTrue(stream.stop())
                self.assertEqual(stream.get_result()["error"], error)
                session.process.assert_not_called()
                session.close.assert_called_once()
                camera.release.assert_called_once()
