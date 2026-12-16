"""独立离线检查：不同尺寸和镜像。仅验证参考图，不代表真人准确率。"""
import cv2
if __package__:
    from .recognizer import ITEMS, Detector, Matcher, read_image, UNKNOWN
else:
    from recognizer import ITEMS, Detector, Matcher, read_image, UNKNOWN


def check():
    engine=Detector(static=True)
    matcher=Matcher()
    stats=[0,0,0]
    try:
        for item in ITEMS:
            image=read_image(item)
            results=[]
            for width in (720, 896):
                b=cv2.resize(image,(width,round(image.shape[0]*width/image.shape[1])),
                             interpolation=cv2.INTER_AREA)
                for frame in (b,cv2.flip(b,1)):
                    match=matcher.classify(engine.detect(frame))
                    ok=match.label==item["id"]
                    stats[0 if ok else 1 if match.label==UNKNOWN else 2]+=1
                    results.append(("OK" if ok else match.label)+f" {match.distance:.2f}")
            print(item["name"],*results)
    finally:
        engine.close()
    print("正确、未知、错认",stats)


if __name__=="__main__":
    check()

