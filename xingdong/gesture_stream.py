"""将手势预览嵌入 Tk，摄像头由手势识别器管理。"""

from collections import deque
from threading import Event, Lock, Thread
from time import monotonic


class PreviewBackend:
    """向预览函数的 backend 参数提供兼容的显示接口，避免弹出第二个 OpenCV 窗口。"""

    def __init__(self, cv, stream):
        self.cv = cv
        self.stream = stream

    def __getattr__(self, key):
        return getattr(self.cv, key)

    def imshow(self, title, frame):
        stream = self.stream
        with stream.lock:
            stream.frame = frame
            stream.frame_at = monotonic()
            stream.events.append(stream.latest)

    def putText(self, *args):
        # Tk 窗口用中文控件代替独立预览的英文提示和退出键。
        return args[0]

    def waitKey(self, delay):
        return 27 if self.stream.cancel.is_set() else -1

    def getWindowProperty(self, *args):
        return 1

    def destroyAllWindows(self):
        pass  # 此后端没有创建 OpenCV 窗口。


class GestureStream:
    def __init__(self, camera_index=0, *, factory=None, cv=None):
        self.camera_index = camera_index
        self.factory = factory
        self.cv = cv
        self.lock = Lock()
        self.cancel = Event()
        self.events = deque(maxlen=150)
        self.latest = self.frame = self.error = None
        self.frame_at = 0
        self.worker = Thread(target=self._run, daemon=True, name="XingDongHands")

    def start(self):
        self.worker.start()
        return True

    def _run(self):
        try:
            from gesture_recognition.gesture_recognizer import GestureRecognizer, preview
            import cv2

            stream = self

            class Reader:
                def __init__(self):
                    self.reader = (stream.factory or GestureRecognizer)()

                @property
                def hands(self):
                    return self.reader.hands

                def process(self, view, *, mirrored):
                    result = self.reader.process(view, mirrored=mirrored)
                    stream.latest = (result, not self.hands)
                    return result

                def close(self):
                    self.reader.close()

            preview(self.camera_index, backend=PreviewBackend(self.cv or cv2, self), factory=Reader)
        except Exception as exc:
            with self.lock:
                self.error = str(exc) or type(exc).__name__

    def get_result(self):
        with self.lock:
            events = tuple(self.events)
            self.events.clear()
            stale = self.frame is not None and monotonic() - self.frame_at > 8
            return dict(frame=self.frame, events=events, camera_open=self.frame is not None,
                        running=self.worker.is_alive(), error="CAMERA_TIMEOUT" if stale else self.error)

    def stop(self):
        self.cancel.set()
        if self.worker.ident is not None:
            self.worker.join(timeout=4)
        return not self.worker.is_alive()
