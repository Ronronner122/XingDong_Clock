import json
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from xingdong.settings import DIGITS, SettingsStore
from xingdong.sound import AlarmSound, DEFAULT_TONE, TONES


class RingtoneTests(unittest.TestCase):
    def test_older_and_unknown_tones_keep_alarm(self):
        with tempfile.TemporaryDirectory() as folder:
            store = SettingsStore(Path(folder) / "settings.json")
            row = dict(alarm_id="x", scheduled_at="2026-12-17T08:45:00",
                       target_count=7, challenge_mode=DIGITS)
            for extra in ({}, {"ringtone": "../missing.wav"}, {"ringtone": []}):
                data = dict(time_text="08:45", target_count=7, alarms=[{**row, **extra}], **extra)
                store.path.write_text(json.dumps(data), encoding="utf-8")
                settings, note = store.load()
                self.assertEqual(note, "")
                self.assertEqual(settings.ringtone, DEFAULT_TONE)
                alarm, = settings.alarms
                self.assertEqual((alarm.ringtone, alarm.challenge_mode, alarm.target_count),
                                 (DEFAULT_TONE, DIGITS, 7))

    def test_all_tones_have_playable_pcm(self):
        for name, path in TONES.values():
            with self.subTest(name=name), wave.open(str(path), "rb") as wav:
                self.assertEqual(wav.getcomptype(), "NONE")
                self.assertEqual(wav.getsampwidth(), 2)
                self.assertIn(wav.getnchannels(), (1, 2))
                self.assertTrue(any(wav.readframes(wav.getframerate() * 2)))

    def setUp(self):
        self.api = SimpleNamespace(SND_FILENAME=1, SND_LOOP=2, SND_ASYNC=4, SND_NODEFAULT=8,
                                   PlaySound=Mock())
        self.root = Mock()
        self.player = AlarmSound(self.root)
        self.enterContext(patch.dict(sys.modules, winsound=self.api))

    @patch("xingdong.sound.sys.platform", "win32")
    def test_loop_and_stop_each_tone(self):
        for key, (_, path) in TONES.items():
            self.assertEqual(self.player.start(key), "")
            self.api.PlaySound.assert_called_with(str(path), 15)
            self.player.stop()
            self.api.PlaySound.assert_called_with(None, 0)

    @patch("xingdong.sound.sys.platform", "win32")
    def test_failed_file_uses_default(self):
        self.api.PlaySound.side_effect = [RuntimeError(), None]
        self.assertIn("默认铃声", self.player.start("radar"))
        self.api.PlaySound.assert_called_with(str(TONES[DEFAULT_TONE][1]), 15)
        self.root.bell.assert_not_called()

    @patch("xingdong.sound.sys.platform", "win32")
    def test_bell_if_both_files_fail(self):
        self.api.PlaySound.side_effect = RuntimeError()
        self.assertIn("系统提示音", self.player.start("seaside"))
        self.root.bell.assert_called_once()
        self.player.stop()
        self.root.after_cancel.assert_called_once_with(self.root.after.return_value)
