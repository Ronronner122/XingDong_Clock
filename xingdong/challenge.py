"""将识别结果转换为挑战状态。所有界面更新留在 Tk 主线程。"""

from concurrent.futures import Future
from threading import Thread
from time import monotonic
from .gesture_stream import GestureStream

from .gesture_tasks import GestureTask, pick_card
from .settings import POSE, DIGITS, PICTURE, TWO_HAND, validate_mode


STAGE_TEXT = {
    "WAITING_FOR_START": "请将双手自然放下",
    "WAITING_FOR_RAISE": "请把双手举过肩",
    "WAITING_FOR_LOWER": "请放下双手",
    "PAUSED": "识别暂停，请重新入镜",
}
ERROR_TEXT = {
    "CAMERA_OPEN_FAILED": "无法打开摄像头。请确认摄像头已连接，关闭占用摄像头的软件后重试。",
    "CAMERA_READ_FAILED": "摄像头画面已中断。请检查连接后重试。",
    "STOP_TIMEOUT": "摄像头释放超时。请重试释放；仍失败时关闭应用后重新打开。",
    "START_FAILED": "未能启动识别。请返回后重试。",
    "CAMERA_TIMEOUT": "等待摄像头画面超时。请检查摄像头和隐私权限后重试。",
    "ENDED_EARLY": "识别提前结束。请返回后重试。",
    "LOAD_FAILED": "识别模块加载失败。请在当前 Python 环境安装 requirements.txt 中的依赖。",
}


def background_call(function):
    future = Future()

    def run():
        try:
            future.set_result(function())
        except Exception as error:
            future.set_exception(error)

    Thread(target=run, daemon=True).start()
    return future


class DemoCounter:
    """模拟入口与真实识别器使用相同的结果字段。"""

    def start(self, target_count):
        self.target = target_count
        self.count = 0
        self.running = True
        return True

    def increment(self):
        if self.running and self.count < self.target:
            self.count += 1

    def get_result(self):
        completed = self.count >= self.target
        return {
            "frame": None,
            "count": self.count,
            "target_count": self.target,
            "stage": "COMPLETED" if completed else "WAITING_FOR_RAISE",
            "completed": completed,
            "camera_open": False,
            "running": self.running,
            "error": None,
        }

    def stop(self):
        self.running = False
        return True


class DemoGesture:
    """按识别器的 5 帧稳定规则模拟一次按钮输入。"""

    def start(self):
        from gesture_recognition.gesture_recognizer import Stability

        self.running = True
        self.events = []
        self.filter = Stability()
        return True

    def show(self, digit):
        from gesture_recognition.gesture_recognizer import UNKNOWN

        raw = UNKNOWN if digit is None else digit
        for _ in range(5):
            self.events.append((self.filter.update(raw), digit is None))

    def get_result(self):
        events, self.events = self.events, []
        return dict(events=events, running=self.running, camera_open=False, frame=None, error=None)

    def stop(self):
        self.running = False
        return True


def load_pose_counter(camera_index):
    from pose_recognition.pose_counter import PoseCounter

    return PoseCounter(camera_index=camera_index)


def load_gesture_counter(camera_index):
    return GestureStream(camera_index)


class Challenge:
    """一轮挑战持有一个计数对象。旧轮次结束释放后，才允许开始下一轮。"""

    def __init__(self, factory, target, demo=False, launch=background_call, *,
                 mode=POSE, sequence=None, card_picker=pick_card):
        self.target = target
        self.demo = demo
        self.count = 0
        self.prompt = "正在打开摄像头…"
        self.frame = None
        self.outcome = None
        self.error = None
        self.cleanup_error = False
        self._counter = None
        self._launch = launch
        self._deadline = monotonic() + 15
        self._cleanup = None
        self.mode = validate_mode(mode)
        self.two_progress = None
        self.hand_count = 0
        self.task = None
        if mode == TWO_HAND:
            self.target = 1
        self._startup = None
        try:
            if mode == DIGITS:
                self.task = GestureTask(sequence=sequence)
            elif mode == PICTURE:
                self.task = GestureTask(card=card_picker())
        except (OSError, ValueError, ImportError) as exc:
            self.finish("error", str(exc))
            return
        if self.task:
            self.target = self.task.target
        self._startup = launch(lambda: self._start(factory))

    def _start(self, factory):
        counter = factory()
        # start() 发生异常时也要保留对象，以便尝试回收已开启的资源。
        try:
            started = counter.start(self.target) if self.mode == POSE else counter.start()
            return counter, started is not False, None
        except Exception as error:
            return counter, False, str(error)

    @property
    def can_leave(self):
        return (
            self.outcome is not None
            and self._startup is None
            and self._cleanup is None
            and self._counter is None
        )

    @property
    def ready_to_close(self):
        return self.can_leave or self.cleanup_error

    def finish(self, outcome, error=None):
        if self.outcome is None:
            self.outcome = outcome
            self.error = error
            self.frame = None

    def simulate_rep(self):
        if self.demo and self._counter is not None and self.outcome is None:
            if self.mode == TWO_HAND:
                self._counter.holding = True
            elif self.mode == POSE:
                self._counter.increment()

    def displayed(self, index):
        if self.mode == TWO_HAND and self.outcome is None and self._counter is not None:
            self._counter.displayed(index)

    def simulate_digit(self, digit):
        if self.demo and self.task and self._counter is not None and self.outcome is None:
            self._counter.show(digit)
            self.tick()

    def retry_cleanup(self):
        if self.cleanup_error and self._counter is not None:
            self.cleanup_error = False
            if self._cleanup is None:
                self._begin_cleanup()
            else:
                # 旧 stop 尚未返回，继续等它，不能并行调用两次。
                self._release_deadline = monotonic() + 7

    def _check_startup(self):
        if self._startup is None:
            return
        if not self._startup.done():
            if monotonic() >= self._deadline:
                self.finish("error", ERROR_TEXT["CAMERA_TIMEOUT"])
            return
        future, self._startup = self._startup, None
        try:
            self._counter, started, details = future.result()
        except Exception as error:
            self.finish("error", f'{ERROR_TEXT["LOAD_FAILED"]}\n{error}')
            return
        if not started:
            message = ERROR_TEXT["START_FAILED"]
            self.finish("error", f"{message}\n{details}" if details else message)

    def _begin_cleanup(self):
        self._release_deadline = monotonic() + 7
        self._cleanup = self._launch(self._counter.stop)

    def _check_cleanup(self):
        if self._startup is not None or self._counter is None or self.cleanup_error:
            return
        if self._cleanup is None:
            self._begin_cleanup()
        if not self._cleanup.done():
            if monotonic() >= self._release_deadline:
                self.cleanup_error = True
            return
        try:
            released = self._cleanup.result()
        except Exception:
            released = False
        self._cleanup = None
        if released:
            self._counter = None
        else:
            self.cleanup_error = True

    def tick(self):
        self._check_startup()
        if self.outcome is not None:
            self._check_cleanup()
            return
        if self._counter is None:
            return
        try:
            self._read_result(self._counter.get_result())
        except Exception as error:
            self.finish("error", f"读取识别状态失败。\n{error}")

    def _read_result(self, result):
        if result.get("error"):
            error_code = str(result["error"])
            self.finish("error", ERROR_TEXT.get(error_code, f"识别出错。\n{error_code}"))
            return
        if self.mode == TWO_HAND:
            self._read_two_hands(result)
            return
        if not self.task:
            self.count = result["count"]
            if result["completed"] and self.count >= self.target:
                self.finish("completed")
                return
        if not result["running"]:
            self.finish("error", ERROR_TEXT["ENDED_EARLY"])
            return
        if not self.demo and (not result["camera_open"] or result["frame"] is None):
            if monotonic() >= self._deadline:
                self.finish("error", ERROR_TEXT["CAMERA_TIMEOUT"])
            return
        self._deadline = monotonic() + 15
        self.frame = result.get("frame")
        if self.task:
            for observation, no_hand in result["events"]:
                self.task.consume(observation, no_hand)
            self.count = self.task.current_index
            self.prompt = self.task.prompt
            if self.task.complete:
                self.finish("completed")
        else:
            self.prompt = STAGE_TEXT.get(result["stage"], "请根据动作提示操作")

    def _read_two_hands(self, result):
        self.two_progress = progress = result["progress"]
        if progress is not None:
            self.target = len(progress.sequence)
            self.count = progress.index
            if progress.completed:
                self.finish("completed")
                return
        if not result["running"]:
            self.finish("error", ERROR_TEXT["ENDED_EARLY"])
            return
        self.hand_count = result["hand_count"]
        self.frame = result["frame"]
        if self.frame is None and not self.demo and monotonic() >= self._deadline:
            self.finish("error", ERROR_TEXT["CAMERA_TIMEOUT"])
