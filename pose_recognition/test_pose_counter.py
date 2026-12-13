
import cv2
from pose_counter import PoseCounter

# 创建识别对象
counter = PoseCounter()

# 设置目标次数为 3
if not counter.start(3):
    print("启动失败，请检查参数或摄像头状态")
    exit()

print("动作识别已启动！")

try:
    while True:

        # 获取识别结果
        result = counter.get_result()

        # 显示摄像头画面
        if result["frame"] is not None:
            cv2.imshow(
                "XingDong - Pose Counter",
                result["frame"]
            )

        # 检查识别错误
        if result["error"]:
            print("识别错误：", result["error"])
            break

        # 检查是否完成
        if result["completed"]:
            print("挑战完成！")
            print(
                f"最终次数：{result['count']}"
                f"/{result['target_count']}"
            )
            break

        # 按 Q 手动退出
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

finally:
    # 停止识别，释放摄像头
    counter.stop()
    cv2.destroyAllWindows()

    print("摄像头已释放")
