"""只在工作线程中读摄像头、运行双手识别并回收资源。"""

from threading import Event, Lock, Thread
from time import monotonic


class TwoHandStream:
    def __init__(self, camera_index=0, mode="random"):
        self.camera_index = camera_index
        self.mode = mode
        self.cancel = Event()
        self.visible = Event()
        self.lock = Lock()
        self.worker = Thread(target=self._run, name="XingDongTwoHands", daemon=True)
        self.progress = self.frame = self.error = None
        self.hand_count = 0
        self.updated = 0

    def start(self):
        self.worker.start()
        return True

    def displayed(self, index):
        # 首张图及每个新字母都须由 Tk 显示后才开始识别。
        with self.lock:
            if self.progress and self.progress.index == index:
                self.visible.set()

    def _run(self):
        try:
            import cv2
            from two_hand_recognition.challenge import TwoHandSession
            from two_hand_recognition.overlay import draw_hands

            if self.cancel.is_set():
                return
            session = TwoHandSession(mode=self.mode, love_probability=0.1)
            try:
                with self.lock:
                    self.progress = session.progress
                if self.cancel.is_set():
                    return
                camera = cv2.VideoCapture(self.camera_index)
                try:
                    if not camera.isOpened():
                        raise RuntimeError("CAMERA_OPEN_FAILED")
                    self._read(camera, session, cv2, draw_hands)
                finally:
                    camera.release()
            finally:
                session.close()
        except Exception as exc:
            with self.lock:
                self.error = str(exc) or type(exc).__name__

    def _read(self, camera, session, cv, draw_hands):
        while not self.cancel.is_set():
            if not self.visible.wait(.1):
                continue
            if self.cancel.is_set():
                return
            ok, frame = camera.read()
            if not ok or frame is None or not frame.size:
                raise RuntimeError("CAMERA_READ_FAILED")
            if self.cancel.is_set():
                return
            view = cv.flip(frame, 1)
            progress = session.process(view)
            # 推理完成后只在预览副本上叠加骨架，不把线条送回识别器。
            preview = view.copy()
            draw_hands(preview, session.hands)
            with self.lock:
                if self.progress.index != progress.index:
                    self.visible.clear()
                self.progress = progress
                self.frame = preview
                self.hand_count = len(session.hands)
                self.updated = monotonic()
            if progress.completed:
                return

    def get_result(self):
        with self.lock:
            stale = self.frame is not None and monotonic() - self.updated > 8
            return dict(progress=self.progress, hand_count=self.hand_count, frame=self.frame,
                        running=self.worker.is_alive(),
                        error=self.error or ("CAMERA_TIMEOUT" if stale else None))

    def stop(self):
        self.cancel.set()
        self.visible.set()
        if self.worker.ident is not None:
            self.worker.join(timeout=4)
        return not self.worker.is_alive()


class DemoTwoHands:
    """模拟输入也交由原有计时器判断，每次点击只模拟当前一步。"""

    def __init__(self, mode="random"):
        self.mode = mode
        self.holding = False

    def start(self):
        from two_hand_recognition.challenge import Challenge
        self.game = Challenge(mode=self.mode, love_probability=0.1)
        return True

    def displayed(self, index):
        pass

    def get_result(self):
        p = self.game.progress
        if self.holding and not p.completed:
            updated = self.game.update(p.target)
            if updated.index != p.index:
                self.holding = False
            p = updated
        return dict(progress=p, frame=None, running=True, hand_count=2, error=None)

    def stop(self):
        self.holding = False
        return True
