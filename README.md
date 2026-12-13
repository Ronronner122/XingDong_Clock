# 醒动 · 动作解锁闹钟

这是 Python 课设的 Windows 本地桌面应用。正式模式用 A 同学交付的 MediaPipe 姿态识别模块。B 模块负责闹钟设置、响铃、界面、识别接入、停铃和异常提示。

## 在 Windows 上运行

与 A 的交接环境一致，建议使用 **64 位 Python 3.11.9**。解压完整 ZIP 后，在含有 `main.py` 的 **XingDong_Clock** 文件夹内打开 PowerShell，依次运行：

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

如果 `py -3.11` 找不到解释器，在中文版 PyCharm 的 **文件 → 设置 → 项目 → Python 解释器**中选择已安装的 Python 3.11，再在项目环境中安装依赖并运行 `main.py`。已经创建且配置好的 `.venv` 可以直接使用第 2、3 条命令。安装后也可以双击 `run.cmd` 启动。

OpenCV 在本项目环境中由 `opencv-contrib-python` 提供，代码仍用 `import cv2`。建议使用项目自己的干净虚拟环境，让它提供唯一的 `cv2`。`pose_recognition` 目录须与 `main.py` 同级，里面保留了 A 模块原始文件。

### 先用模拟模式检查 B

有 Python 3.11 和 Tkinter 即可试用，无需摄像头和第三方依赖：

```powershell
py -3.11 main.py --demo
```

也可双击 `run-demo.cmd`。点击「立即试响」，再点三次「模拟完成一次」，可以检查响铃、计数、自动停铃和结束画面。模拟模式的设置和正式模式分开保存。

### 正式模式自测

1. 打开应用，先使用「立即试响」。站在摄像头前，确保双肩和双手在画面内。
2. 根据提示先放下双手，接着举过肩、再放下。维持姿势片刻，等待界面状态切换。完整动作计一次。
3. 做足次数后应自动停铃，并显示挑战完成。回设置页后可再次试响。
4. 验证真实定时功能时，将时间设为之后一两分钟，点击「保存闹钟」。每次保存安排一次响铃，时刻已过则安排到次日。保持电脑唤醒且应用运行。
5. 默认摄像头索引为 0。若有多个摄像头，可在启动命令末尾加 `--camera 1`。摄像头失败时，先检查 Windows 隐私权限和是否有其他软件占用。用 `--camera 9999` 可演示设备索引无效时的错误提示。

## 文件位置

| 文件 | 用途 |
|---|---|
| `main.py` | 启动程序，选择正式模式或模拟模式 |
| `xingdong/app.py` | 三个界面、定时触发、预览和业务流程 |
| `xingdong/settings.py` | 输入校验、下一次响铃时间、JSON 保存与读取 |
| `xingdong/challenge.py` | A/B 接口调用、每轮状态、后台清理、独立模拟 |
| `xingdong/sound.py`、`assets/alarm.wav` | Windows 铃声循环播放与停止，WAV 为程序合成 |
| `pose_recognition/` | 组员提供的 A 模块 |
| `tests/` | 闹钟、挑战状态、界面和 A/B 接口测试 |
| `docs/B模块实验报告与联调记录.md` | 可并入课程实验报告的 B 部分、测试结果及真机验收表 |
| `docs/界面截图/` | 模拟模式的三个界面截图 |

设置默认保存在 `%LOCALAPPDATA%\XingDong\settings.json`。演示过程中预览画面在内存中处理。

## 运行测试

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

测试覆盖定时只触发一次、手动退出、新轮次重置、摄像头错误和使用模拟画面及关键点的 A/B 联动。 Windows 真机响铃与真实摄像头动作另按报告中的清单验收。
