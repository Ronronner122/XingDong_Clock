"""醒动项目入口。"""

import argparse
import tkinter as tk

from xingdong.app import AlarmApp


def main():
    parser = argparse.ArgumentParser(description="醒动 · 动作解锁闹钟")
    parser.add_argument("--demo", action="store_true", help="使用模拟计数，无需摄像头")
    parser.add_argument("--camera", type=int, default=0, help="摄像头索引，默认为 0")
    args = parser.parse_args()
    if args.camera < 0:
        parser.error("摄像头索引须为非负整数")
    root = tk.Tk()
    AlarmApp(root, demo=args.demo, camera_index=args.camera)
    root.mainloop()


if __name__ == "__main__":
    main()
