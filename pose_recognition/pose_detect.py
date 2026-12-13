
import cv2
import mediapipe as mp

# 初始化 MediaPipe Pose
mp_pose = mp.solutions.pose
mp_drawing = mp.solutions.drawing_utils

# 打开摄像头
cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)

if not cap.isOpened():
    print("摄像头打开失败！")
    exit()

print("人体姿态识别启动成功！")

# 需要重点识别的四个关键点
key_points = {
    "LEFT_SHOULDER": mp_pose.PoseLandmark.LEFT_SHOULDER,
    "RIGHT_SHOULDER": mp_pose.PoseLandmark.RIGHT_SHOULDER,
    "LEFT_WRIST": mp_pose.PoseLandmark.LEFT_WRIST,
    "RIGHT_WRIST": mp_pose.PoseLandmark.RIGHT_WRIST
}

# 创建姿态识别器
with mp_pose.Pose(
    static_image_mode=False,
    model_complexity=1,
    smooth_landmarks=True,
    min_detection_confidence=0.5,
    min_tracking_confidence=0.5
) as pose:

    while True:
        ret, frame = cap.read()

        if not ret:
            print("无法读取摄像头画面")
            break

        # 镜像显示
        frame = cv2.flip(frame, 1)

        # 转换为 RGB 格式
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        # 进行人体姿态识别
        results = pose.process(rgb_frame)

        # 获取画面尺寸
        height, width, _ = frame.shape

        if results.pose_landmarks:

            # 绘制人体骨架
            mp_drawing.draw_landmarks(
                frame,
                results.pose_landmarks,
                mp_pose.POSE_CONNECTIONS
            )

            # 获取关键点
            landmarks = results.pose_landmarks.landmark

            for name, landmark_id in key_points.items():

                point = landmarks[landmark_id.value]

                # 只处理可信度较高的关键点
                if point.visibility > 0.5:

                    x = int(point.x * width)
                    y = int(point.y * height)

                    # 绘制关键点
                    cv2.circle(
                        frame,
                        (x, y),
                        8,
                        (0, 255, 0),
                        -1
                    )

                    # 显示关键点名称
                    cv2.putText(
                        frame,
                        name,
                        (x + 10, y - 10),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.5,
                        (0, 255, 0),
                        2
                    )

                    # 输出坐标
                    cv2.putText(
                        frame,
                        f"({x}, {y})",
                        (x + 10, y + 20),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.45,
                        (255, 255, 0),
                        1
                    )

        else:
            cv2.putText(
                frame,
                "No person detected",
                (30, 50),
                cv2.FONT_HERSHEY_SIMPLEX,
                1,
                (0, 0, 255),
                2
            )

        # 显示画面
        cv2.imshow("XingDong - Pose Detection", frame)

        # 按 Q 退出
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

# 释放资源
cap.release()
cv2.destroyAllWindows()

print("姿态识别已关闭！")
