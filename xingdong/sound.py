"""使用 Windows 自带的 WinSound 循环播放项目铃声。"""

import sys
from pathlib import Path


class AlarmSound:
    def __init__(self, root):
        self.root = root
        self._callback = None
        self._active = False

    def start(self):
        if self._active:
            return ""
        self._active = True
        if sys.platform == "win32":
            import winsound

            alarm_file = Path(__file__).resolve().parent.parent / "assets" / "alarm.wav"
            try:
                winsound.PlaySound(
                    str(alarm_file), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP
                )
                return ""
            except RuntimeError:
                self._fallback_bell()
                return "铃声文件播放失败，已改用系统提示音。"
        self._fallback_bell()
        return ""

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
