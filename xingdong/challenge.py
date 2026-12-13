"""将 A 模块识别结果转换为挑战状态。所有界面更新留在 Tk 主线程。"""

from concurrent.futures import Future
from threading import Thread
from time import monotonic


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
    """模拟入口使用与 A 模块相同的结果字段。"""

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


def load_pose_counter(camera_index):
    from pose_recognition.pose_counter import PoseCounter

    return PoseCounter(camera_index=camera_index)


class Challenge:
    """一轮挑战持有一个计数对象。旧轮次结束释放后，才允许开始下一轮。"""

    def __init__(self, factory, target, demo=False, launch=background_call):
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
        self._startup = launch(lambda: self._start(factory))

    def _start(self, factory):
        counter = factory()
        # start() 发生异常时也要保留对象，以便尝试回收已开启的资源。
        try:
            return counter, counter.start(self.target), None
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
            self._counter.increment()

    def retry_cleanup(self):
        if self.cleanup_error and self._counter is not None:
            self.cleanup_error = False
            self._cleanup = self._launch(self._counter.stop)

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

    def _check_cleanup(self):
        if self._startup is not None or self._counter is None or self.cleanup_error:
            return
        if self._cleanup is None:
            self._cleanup = self._launch(self._counter.stop)
        if not self._cleanup.done():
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
            result = self._counter.get_result()
        except Exception as error:
            self.finish("error", f"读取识别状态失败。\n{error}")
            return

        self.count = result["count"]
        if result["error"]:
            error_code = result["error"]
            self.finish("error", ERROR_TEXT.get(error_code, f"识别出错。\n{error_code}"))
        elif result["completed"] and self.count >= self.target:
            self.finish("completed")
        elif not result["running"]:
            self.finish("error", ERROR_TEXT["ENDED_EARLY"])
        elif not self.demo and (not result["camera_open"] or result["frame"] is None):
            if monotonic() >= self._deadline:
                self.finish("error", ERROR_TEXT["CAMERA_TIMEOUT"])
        else:
            self.frame = result["frame"]
            self.prompt = STAGE_TEXT.get(result["stage"], "请根据动作提示操作")
