"""仅更换图库后手动运行，正常启动从已生成的模板读取。"""
import json
import cv2
if __package__:
    from .recognizer import ASSETS, ITEMS, Detector, read_image, features
else:
    from recognizer import ASSETS, ITEMS, Detector, read_image, features


def build():
    bank={}
    engine=Detector(static=True)
    try:
        for item in ITEMS:
            image=read_image(item)
            samples=[]
            for width in (640,1000):
                view=cv2.resize(image,(width,round(image.shape[0]*width/image.shape[1])),
                                interpolation=cv2.INTER_AREA)
                hands=engine.detect(view)
                if features(hands) is not None:
                    samples.append([p.round(2).tolist() for p in hands])
            print(item["name"],len(samples))
            bank[item["id"]]=samples
    finally:
        engine.close()
    if not all(bank.values()):
        raise ValueError("缺少有效双手参考点，保留旧模板")
    (ASSETS/"templates.json").write_text(json.dumps(bank),encoding="utf8")


if __name__=="__main__":
    build()

