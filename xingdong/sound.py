"""本地 WAV 铃声。配置中只保存铃声编号，避免项目换目录后失效。"""

import sys
from pathlib import Path


ASSETS = Path(__file__).resolve().parent.parent / "assets"
DEFAULT_TONE = "default"
TONES = {
    DEFAULT_TONE: ("醒动默认", ASSETS / "alarm.wav"),
    "radar": ("雷达", ASSETS / "ringtones/radar.wav"),
    "seaside": ("海边", ASSETS / "ringtones/seaside.wav"),
    "sencha": ("煎茶", ASSETS / "ringtones/sencha.wav"),
    "slow_rise": ("缓慢上升", ASSETS / "ringtones/slow_rise.wav"),
}


def valid_tone(key):
    return key if isinstance(key, str) and key in TONES else DEFAULT_TONE


class AlarmSound:
    def __init__(self, root):
        self.root = root
        self._callback = None
        self._active = False

    def start(self, ringtone=DEFAULT_TONE):
        if self._active:
            return ""
        self._active = True
        if sys.platform == "win32":
            import winsound

            flags = (winsound.SND_FILENAME | winsound.SND_ASYNC |
                     winsound.SND_LOOP | winsound.SND_NODEFAULT)
            key = valid_tone(ringtone)
            candidates = (key,) if key == DEFAULT_TONE else (key, DEFAULT_TONE)
            for candidate in candidates:
                path = TONES[candidate][1]
                try:
                    if path.is_file():
                        winsound.PlaySound(str(path), flags)
                        return "" if candidate == key else "所选铃声无法播放，已改用醒动默认铃声。"
                except (OSError, RuntimeError):
                    continue
            self._fallback_bell()
            return "铃声文件播放失败，已改用系统提示音。"
        self._fallback_bell()
        return "当前系统不支持 Windows 铃声播放，已改用系统提示音。"

    def _fallback_bell(self):
        self.root.bell()
        self._callback = self.root.after(1200, self._fallback_bell)

    def stop(self):
        if not self._active:
            return
        self._active = False
        if self._callback is not None:
            self.root.after_cancel(self._callback)
            self._callback = None
        elif sys.platform == "win32":
            import winsound

            winsound.PlaySound(None, 0)
