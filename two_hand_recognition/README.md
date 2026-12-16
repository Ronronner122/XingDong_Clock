# 醒动 V3.0 双手挑战（A 模块）

在项目根目录、原有 .venv 环境下运行。默认从 assets/two_hand_gesture 读取 14 张照片与关键点模板，路径根据源码所在目录解析。无需新装依赖。

## 测试与运行

```powershell
python -m unittest discover -s two_hand_recognition -v
python -m two_hand_recognition.check_images
python -m two_hand_recognition.two_hand_challenge
python -m two_hand_recognition.two_hand_challenge --mode love
python -m two_hand_recognition.two_hand_challenge --practice --mode letter_l
```

也可直接在 PyCharm 中运行 two_hand_challenge.py。摄像头编号默认 0，可用 --camera 1。摄像头驱动输出已经镜像时传 --mirrored。程序不保存摄像头画面。

- T 练习当前图，A / D 上一张或下一张。练习通过后停留，按 T 可重试。
- L 开始 LOVE，R 重新随机，Q 或 Esc 退出。以上换题快捷键仅用于独立测试窗口。
- 90% 普通款，14 张等概率，包含每个字母。10% 隐藏款，可通过 --love-probability 0.1 调整。
- 普通保持 1 秒，LOVE 每位 0.8 秒。至少四帧。08、10、12、14 短暂漏检时冻结进度，漏检超过 0.45 秒、错认超过 0.20 秒或断帧超过 0.45 秒则重计。其余动作未命中即重计。已完成的字母不回退。
- 两手完整入镜。做 O、V 时让画面中线穿过双手之间。双手比枪时尽量露出双腕，避免前手完全盖住后手。允许整体镜像。

## 交接

```python
from two_hand_recognition.challenge import TwoHandSession

# 每次响铃只创建一轮，在同一后台线程持续送入 BGR 帧。
session = TwoHandSession()
try:
    target_image = session.progress.image_path
    # 以下两行在调用方的读帧循环中运行
    p = session.process(frame)
    completed = p.completed
finally:
    session.close()  # 放在整轮结束或异常清理处
```

进度含 sequence、index（已完成数量）、target、image_path、hold（0 到 1）、recognized、completed。完成后 target 与 image_path 均为 None。识别不确定返回 UNKNOWN。调用方持有摄像头并处理停铃、取消与异常。独立 run_challenge() 另开摄像头和窗口，不能与应用读帧同时使用。

## 素材与限制

gestures.json 确定顺序、标识、图片和中文名。templates.json 由 build_templates.py 生成。只有更换素材时才需要重建，先备份旧模板。原始照片来自项目成员提供的图片，发布前确认素材授权。 

识别按双手二维形状、相对位置、指尖距离做模板匹配。静态参考图复认只能检查程序流程，不代表跨用户准确率，也不能区分真人与照片。先在练习模式逐张试做，记录容易误识别的目标、显示结果和保持时长。尤其注意四种爱心、字母 O/V 及两类叠手动作。

