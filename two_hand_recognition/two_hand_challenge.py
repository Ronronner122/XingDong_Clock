"""直接运行进入随机挑战。按 T 逐个测试，左右用 A/D 切换，L 体验 LOVE。"""
import argparse
from functools import lru_cache
from time import monotonic
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
if __package__:
    from .challenge import Challenge, TwoHandSession, LOVE
    from .recognizer import IDS, ITEMS, NAMES, UNKNOWN, read_image
else:
    from challenge import Challenge, TwoHandSession, LOVE
    from recognizer import IDS, ITEMS, NAMES, UNKNOWN, read_image

EASY = {
    "heart_finger": "食指微弯，中指向下围心尖，可留小缝",
    "inverted_v": "双手各比剪刀手，斜向下，分开即可",
    "finger_heart": "两手各捏拇指和食指，朝上，不必交叉",
    "finger_gun": "一手横指、拇指朝上，另一拳靠近手腕",
}
TITLE="XingDong 3.0"
INK="#26223c"
PURPLE="#6851b5"
GREEN="#147c63"


@lru_cache(None)
def font(size):
    return ImageFont.truetype("msyh.ttc",size)


@lru_cache(14)
def reference(key):
    img=Image.fromarray(cv2.cvtColor(read_image(ITEMS[IDS.index(key)]),cv2.COLOR_BGR2RGB))
    img.thumbnail((405,325),Image.Resampling.LANCZOS)
    return img


def render(frame,session,testing=False):
    p=session.progress
    love=p.sequence==LOVE
    target=p.target if not p.completed else p.sequence[-1]
    bg=Image.new("RGB",(1080,640),"#f6f4fc")
    draw=ImageDraw.Draw(bg)
    def text(x,y,t,size=19,color=INK):
        draw.text((x,y),t,font=font(size),fill=color,anchor="lm")
    text(26,37,"醒动   /   双手挑战",26)
    text(300,38,"单项练习" if testing else "隐藏款    LOVE" if love else "随机挑战",20,PURPLE)
    if love:
        for i,k in enumerate("LOVE"):
            x=762+74*i
            color=GREEN if i<p.index else PURPLE if i==p.index else "#ded9ed"
            draw.rounded_rectangle((x,13,x+64,61),12,fill=color)
            text(x+25,36,k,24,"white" if i<=p.index else INK)
    else:
        text(882,38,f"手势图鉴    {IDS.index(target)+1:02} / 14",18,PURPLE)
    draw.rounded_rectangle((22,78,456,481),20,fill="white")
    img=reference(target)
    if target in EASY:

        small=img.copy()
        small.thumbnail((397,293),Image.Resampling.LANCZOS)
        bg.paste(small,(239-small.width//2,236-small.height//2))
        draw.text((239,407),NAMES[target],anchor="mm",font=font(24),fill=INK)
        draw.text((239,449),"也可："+EASY[target],anchor="mm",font=font(16),fill=PURPLE)
    else:
        bg.paste(img,(239-img.width//2,253-img.height//2))
        draw.text((239,441),NAMES[target],anchor="mm",font=font(26),fill=INK)
    view=frame.copy()
    h,w=view.shape[:2]
    for hand in session.hands:
        pts=hand.astype(np.int32)
        for j in (1,5,9,13,17):
            cv2.polylines(view,[pts[[0,j,j+1,j+2,j+3]]],False,(135,240,136),2)
        for q in pts:
            cv2.circle(view,tuple(q),3,(255,255,255),-1)
    cv2.line(view,(w//2,0),(w//2,h),(179,168,203),1)
    ratio=min(582/w,403/h)
    preview=cv2.resize(view,(int(w*ratio),int(h*ratio)))
    bg.paste(Image.fromarray(cv2.cvtColor(preview,cv2.COLOR_BGR2RGB)),
             (767-preview.shape[1]//2,280-preview.shape[0]//2))
    if p.completed:
        hint="挑战完成！" if not testing else "练习通过，按 D 试下一张"
    elif p.hold>0 and p.recognized!=target:
        hint="进度暂停，请保持原动作"
    elif p.hold>0:
        hint=session.match.reason+"，保持动作"
    elif p.recognized==UNKNOWN:
        if len(session.hands)<2:
            hint=f"检测到 {len(session.hands)} 只手，请露出双腕"
        else:
            hint={
                **EASY,
            }.get(target,session.match.reason)
    else:
        hint="请模仿左侧的"+NAMES[target]
    text(28,517,hint,21,GREEN if p.hold else INK)
    text(598,517,"当前识别   "+NAMES.get(p.recognized,"未确认"),19,PURPLE)
    text(966,517,f"{int(p.hold*100)} %",19,GREEN)
    draw.rounded_rectangle((27,547,1053,560),6,fill="#ded9ed")
    if p.hold:
        draw.rounded_rectangle((27,547,27+int(1026*p.hold),560),6,fill=GREEN)
    text(28,600,"T  单项练习     A / D  上一张 / 下一张     L  LOVE     R  随机一轮     Q / Esc  退出",17)
    return cv2.cvtColor(np.array(bg),cv2.COLOR_RGB2BGR)


def run_challenge(camera_index=0, mode="random", mirrored=False, love_probability=.1,
                  *, practice=False, backend=cv2, factory=TwoHandSession):
    """普通和 LOVE 完成返回 True，练习、退出返回 False。仅供独立预览。"""
    cv=backend
    cam=cv.VideoCapture(camera_index)
    try:
        if not cam.isOpened():
            raise RuntimeError("摄像头打开失败，请关闭其他预览或更换设备编号")
        session=factory(mode,love_probability)
        try:
            cv.namedWindow(TITLE,cv.WINDOW_NORMAL)
            cv.resizeWindow(TITLE,1080,640)
            while True:
                ok,frame=cam.read()
                if not ok or frame is None:
                    raise RuntimeError("摄像头读取失败")
                view=frame if mirrored else cv.flip(frame,1)
                if not session.progress.completed:
                    session.process(view)
                else:
                    session.hands=[]
                cv.imshow(TITLE,render(view,session,practice))
                if session.progress.completed and not practice:
                    until=monotonic()+1.2
                    while monotonic()<until:
                        if cv.waitKey(30)>=0 or cv.getWindowProperty(TITLE,cv.WND_PROP_VISIBLE)<1:
                            break
                    return True
                key=cv.waitKey(5)&255
                if key in (27,81,113) or cv.getWindowProperty(TITLE,cv.WND_PROP_VISIBLE)<1:
                    return False
                cmd=chr(key).lower()
                if cmd in ("a","d","t","l","r"):
                    p=session.progress
                    i=IDS.index(p.target or p.sequence[-1])
                    practice=cmd in ("a","d","t")
                    if practice:
                        new_mode=IDS[(i+{"a":-1,"d":1,"t":0}[cmd])%len(IDS)]
                    else:
                        new_mode="love" if cmd=="l" else "random"
                    session.game=Challenge(new_mode,love_probability)
        finally:
            session.close()
    finally:
        cam.release()
        try:
            cv.destroyWindow(TITLE)
        except cv2.error:
            pass


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--camera",type=int,default=0)
    parser.add_argument("--mirrored",action="store_true")
    parser.add_argument("--mode",choices=["love","random",*IDS],default="random")
    parser.add_argument("--practice",action="store_true")
    parser.add_argument("--love-probability",type=float,default=.1)
    a=parser.parse_args()
    passed=run_challenge(a.camera,a.mode,a.mirrored,a.love_probability,practice=a.practice)
    print("挑战完成" if passed else "退出预览")



