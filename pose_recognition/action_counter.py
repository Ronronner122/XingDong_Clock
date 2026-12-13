
import cv2
import mediapipe as mp

mp_pose = mp.solutions.pose
mp_drawing = mp.solutions.drawing_utils

cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)

if not cap.isOpened():
    print("摄像头打开失败！")
    exit()

# 动作计数
count = 0

# 动作状态
stage = "等待起始姿势"

# 连续稳定帧数
stable_frames = 0
REQUIRED_FRAMES = 5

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
            break

        frame = cv2.flip(frame, 1)

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results = pose.process(rgb)

        if results.pose_landmarks:

            landmarks = results.pose_landmarks.landmark

            # 获取四个关键点
            left_shoulder = landmarks[
                mp_pose.PoseLandmark.LEFT_SHOULDER.value
            ]
            right_shoulder = landmarks[
                mp_pose.PoseLandmark.RIGHT_SHOULDER.value
            ]
            left_wrist = landmarks[
                mp_pose.PoseLandmark.LEFT_WRIST.value
            ]
            right_wrist = landmarks[
                mp_pose.PoseLandmark.RIGHT_WRIST.value
            ]

            # 检查关键点可信度
            visible = all(
                p.visibility > 0.5
                for p in [
                    left_shoulder,
                    right_shoulder,
                    left_wrist,
                    right_wrist
                ]
            )

            if visible:

                # 手腕比肩膀高：y 值更小
                both_up = (
                    left_wrist.y < left_shoulder.y - 0.03
                    and
                    right_wrist.y < right_shoulder.y - 0.03
                )

                # 手腕低于肩膀
                both_down = (
                    left_wrist.y > left_shoulder.y + 0.03
                    and
                    right_wrist.y > right_shoulder.y + 0.03
                )

                # 状态判断
                if stage == "等待起始姿势":

                    if both_down:
                        stable_frames += 1
                    else:
                        stable_frames = 0

                    if stable_frames >= REQUIRED_FRAMES:
                        stage = "等待举手"
                        stable_frames = 0

                elif stage == "等待举手":

                    if both_up:
                        stable_frames += 1
                    else:
                        stable_frames = 0

                    if stable_frames >= REQUIRED_FRAMES:
                        stage = "等待放下"
                        stable_frames = 0

                elif stage == "等待放下":

                    if both_down:
                        stable_frames += 1
                    else:
                        stable_frames = 0

                    if stable_frames >= REQUIRED_FRAMES:
                        count += 1
                        stage = "等待举手"
                        stable_frames = 0

                # 绘制人体骨架
                mp_drawing.draw_landmarks(
                    frame,
                    results.pose_landmarks,
                    mp_pose.POSE_CONNECTIONS
                )

            else:
                # 关键点不可靠，暂停并重新校准
                stage = "等待起始姿势"
                stable_frames = 0

                cv2.putText(
                    frame,
                    "Please show your arms",
                    (30, 100),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.8,
                    (0, 0, 255),
                    2
                )

        else:
            # 画面中没有可靠人体
            stage = "等待起始姿势"
            stable_frames = 0

            cv2.putText(
                frame,
                "No person detected",
                (30, 100),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (0, 0, 255),
                2
            )

        # 显示计数
        cv2.putText(
            frame,
            f"Count: {count}",
            (30, 50),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.2,
            (0, 255, 0),
            3
        )

        # 显示当前状态（英文）
        stage_display = {
            "等待起始姿势": "WAITING FOR START",
            "等待举手": "RAISE BOTH ARMS",
            "等待放下": "LOWER BOTH ARMS"
        }

        cv2.putText(
            frame,
            stage_display.get(stage, stage),
            (30, 140),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (255, 255, 0),
            2
        )

        cv2.imshow("XingDong - Action Counter", frame)

        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

cap.release()
cv2.destroyAllWindows()

print("本次完成次数：", count)
print("动作识别结束！")
