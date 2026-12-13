
import cv2

# 打开电脑默认摄像头
cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)

# 检查摄像头是否成功打开
if not cap.isOpened():
    print("摄像头打开失败！请检查摄像头连接。")
    exit()

print("摄像头打开成功！")

while True:
    # 读取摄像头画面
    ret, frame = cap.read()

    if not ret:
        print("无法读取摄像头画面")
        break

    # 左右镜像
    frame = cv2.flip(frame, 1)

    # 显示画面
    cv2.imshow("XingDong - Camera Test", frame)

    # 按 Q 退出
    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

# 释放摄像头
cap.release()
cv2.destroyAllWindows()

print("摄像头已关闭")
