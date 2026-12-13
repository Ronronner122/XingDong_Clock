
import cv2
import mediapipe as mp
import threading


class PoseCounter:
    """
    醒动项目：姿态识别与动作计数模块

    负责：
    1. 摄像头读取
    2. MediaPipe 人体姿态识别
    3. 双手举起、放下判断
    4. 稳定帧过滤
    5. 动作计数
    6. 暂停、恢复和摄像头释放
    """

    def __init__(
        self,
        camera_index=0,
        visibility_threshold=0.5,
        required_frames=5
    ):
        self.camera_index = camera_index
        self.visibility_threshold = visibility_threshold
        self.required_frames = required_frames

        # MediaPipe 初始化
        self.mp_pose = mp.solutions.pose
        self.mp_drawing = mp.solutions.drawing_utils

        # 线程与锁
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread = None

        # 识别数据
        self.count = 0
        self.target_count = 0
        self.stage = "IDLE"
        self.completed = False

        # 摄像头及运行状态
        self.camera_open = False
        self.running = False
        self.error = None
        self.frame = None

        # 动作判断数据
        self.stable_frames = 0
        self.needs_recalibration = True

    # ==================================
    # 1. 开始本轮识别
    # ==================================
    def start(self, target_count):

        try:
            target_count = int(target_count)
        except (TypeError, ValueError):
            return False

        if target_count <= 0:
            return False

        # 防止重复启动
        if self._thread is not None and self._thread.is_alive():
            return False

        self._stop_event.clear()

        with self._lock:
            self.count = 0
            self.target_count = target_count
            self.stage = "WAITING_FOR_START"
            self.completed = False

            self.camera_open = False
            self.running = True
            self.error = None
            self.frame = None

            self.stable_frames = 0
            self.needs_recalibration = True

        # 在独立线程中运行摄像头
        self._thread = threading.Thread(
            target=self._run,
            daemon=True
        )

        self._thread.start()

        return True

    # ==================================
    # 2. 摄像头与姿态识别主循环
    # ==================================
    def _run(self):

        cap = cv2.VideoCapture(
            self.camera_index,
            cv2.CAP_DSHOW
        )

        if not cap.isOpened():
            cap.release()

            with self._lock:
                self.error = "CAMERA_OPEN_FAILED"
                self.stage = "ERROR"
                self.running = False

            return

        with self._lock:
            self.camera_open = True

        try:
            with self.mp_pose.Pose(
                static_image_mode=False,
                model_complexity=1,
                smooth_landmarks=True,
                min_detection_confidence=0.5,
                min_tracking_confidence=0.5
            ) as pose:

                while not self._stop_event.is_set():

                    ret, frame = cap.read()

                    if not ret:
                        with self._lock:
                            self.error = "CAMERA_READ_FAILED"
                            self.stage = "ERROR"
                        break

                    # 镜像显示
                    frame = cv2.flip(frame, 1)

                    # 转换为 RGB
                    rgb_frame = cv2.cvtColor(
                        frame,
                        cv2.COLOR_BGR2RGB
                    )

                    # 姿态识别
                    results = pose.process(rgb_frame)

                    if results.pose_landmarks:

                        # 绘制人体骨架
                        self.mp_drawing.draw_landmarks(
                            frame,
                            results.pose_landmarks,
                            self.mp_pose.POSE_CONNECTIONS
                        )

                        # 更新动作状态
                        self._update_action(
                            results.pose_landmarks.landmark
                        )

                    else:
                        # 未检测到人体
                        self._update_action(None)

                    # 获取当前数据
                    with self._lock:
                        count = self.count
                        target = self.target_count
                        stage = self.stage
                        completed = self.completed

                    # 绘制计数
                    cv2.putText(
                        frame,
                        f"Count: {count}/{target}",
                        (30, 50),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        1,
                        (0, 255, 0),
                        2
                    )

                    # 绘制动作状态
                    cv2.putText(
                        frame,
                        stage,
                        (30, 90),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.7,
                        (255, 255, 0),
                        2
                    )

                    # 保存最新画面
                    with self._lock:
                        self.frame = frame.copy()

                    # 达到目标次数后结束本轮
                    if completed:
                        break

        except Exception as e:
            with self._lock:
                self.error = str(e)
                self.stage = "ERROR"

        finally:
            # 无论正常结束还是发生异常，都释放摄像头
            cap.release()

            with self._lock:
                self.camera_open = False
                self.running = False

                if not self.completed and self.error is None:
                    self.stage = "STOPPED"

    # ==================================
    # 3. 动作判断与计数
    # ==================================
    def _update_action(self, landmarks):

        # 没有检测到人体
        if landmarks is None:

            with self._lock:
                if not self.completed:
                    self.stage = "PAUSED"
                    self.stable_frames = 0
                    self.needs_recalibration = True

            return

        # 获取四个关键点
        left_shoulder = landmarks[
            self.mp_pose.PoseLandmark.LEFT_SHOULDER.value
        ]

        right_shoulder = landmarks[
            self.mp_pose.PoseLandmark.RIGHT_SHOULDER.value
        ]

        left_wrist = landmarks[
            self.mp_pose.PoseLandmark.LEFT_WRIST.value
        ]

        right_wrist = landmarks[
            self.mp_pose.PoseLandmark.RIGHT_WRIST.value
        ]

        points = [
            left_shoulder,
            right_shoulder,
            left_wrist,
            right_wrist
        ]

        # 检查关键点可信度
        visible = all(
            point.visibility > self.visibility_threshold
            for point in points
        )

        if not visible:

            with self._lock:
                if not self.completed:
                    self.stage = "PAUSED"
                    self.stable_frames = 0
                    self.needs_recalibration = True

            return

        # 手腕高于肩膀：y 值更小
        both_up = (
            left_wrist.y < left_shoulder.y - 0.03
            and
            right_wrist.y < right_shoulder.y - 0.03
        )

        # 双手重新放下
        both_down = (
            left_wrist.y > left_shoulder.y + 0.03
            and
            right_wrist.y > right_shoulder.y + 0.03
        )

        with self._lock:

            if self.completed:
                return

            # 画面恢复后，要求重新回到起始姿势
            if self.needs_recalibration:
                self.stage = "WAITING_FOR_START"
                self.needs_recalibration = False
                self.stable_frames = 0

            # 等待起始姿势
            if self.stage == "WAITING_FOR_START":

                if both_down:
                    self.stable_frames += 1
                else:
                    self.stable_frames = 0

                if self.stable_frames >= self.required_frames:
                    self.stage = "WAITING_FOR_RAISE"
                    self.stable_frames = 0

            # 等待举起双手
            elif self.stage == "WAITING_FOR_RAISE":

                if both_up:
                    self.stable_frames += 1
                else:
                    self.stable_frames = 0

                if self.stable_frames >= self.required_frames:
                    self.stage = "WAITING_FOR_LOWER"
                    self.stable_frames = 0

            # 等待放下双手
            elif self.stage == "WAITING_FOR_LOWER":

                if both_down:
                    self.stable_frames += 1
                else:
                    self.stable_frames = 0

                if self.stable_frames >= self.required_frames:

                    self.count += 1
                    self.stable_frames = 0

                    if self.count >= self.target_count:
                        self.completed = True
                        self.stage = "COMPLETED"

                    else:
                        self.stage = "WAITING_FOR_RAISE"

    # ==================================
    # 4. 获取识别结果
    # ==================================
    def get_result(self):

        with self._lock:

            current_frame = None

            if self.frame is not None:
                current_frame = self.frame.copy()

            return {
                "frame": current_frame,
                "count": self.count,
                "target_count": self.target_count,
                "stage": self.stage,
                "completed": self.completed,
                "camera_open": self.camera_open,
                "running": self.running,
                "error": self.error
            }

    # ==================================
    # 5. 手动停止并释放摄像头
    # ==================================
    def stop(self):

        self._stop_event.set()

        thread = self._thread

        if thread is not None and thread.is_alive():
            thread.join(timeout=5)

            if thread.is_alive():
                with self._lock:
                    self.error = "STOP_TIMEOUT"

                return False

        with self._lock:
            self.camera_open = False
            self.running = False

            if not self.completed and self.error is None:
                self.stage = "STOPPED"

        return True

    # ==================================
    # 6. 重置计数
    # ==================================
    def reset(self):

        with self._lock:

            self.count = 0
            self.stable_frames = 0
            self.completed = False
            self.error = None

            self.needs_recalibration = True

            if self.running:
                self.stage = "WAITING_FOR_START"
            else:
                self.stage = "IDLE"
