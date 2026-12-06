from pathlib import Path

import cv2
from ultralytics import YOLO


# ===================== 你可以修改的设置 =====================

# ESP32-CAM 视频流：电脑需连接设备热点或可访问该地址的网络。
CAMERA_SOURCE = "http://192.168.4.1:81/stream"

# ② 要检测哪些类别：
# None 表示不筛选，显示模型认识的所有类别。第一次建议保持 None。
# 如果只想识别人、杯子、手机，把下一行改成：
# TARGET_NAMES = ["person", "cup", "cell phone"]
TARGET_NAMES = None

# ③ 最低置信度：先不用改。调低会显示更多框，但误检也可能增加。
CONFIDENCE = 0.45

# ==========================================================


def main():
    # 从 yolo.py 所在目录找模型，不依赖终端当前在哪个目录。
    model_path = Path(__file__).resolve().with_name("yolo11n.pt")
    if not model_path.is_file():
        raise SystemExit(f"未找到模型，请确认模型在这里：\n{model_path}")

    print("正在加载本地 YOLO11 模型……")
    model = YOLO(str(model_path))

    # 从模型本身读取类别名称，不用自己记数字编号。
    name_to_id = {name: class_id for class_id, name in model.names.items()}
    print("当前模型支持的类别：")
    print(", ".join(name_to_id))

    class_ids = None
    if TARGET_NAMES is not None:
        unknown = [name for name in TARGET_NAMES if name not in name_to_id]
        if unknown:
            raise SystemExit(
                f"模型不认识这些类别：{unknown}\n"
                "请从上面打印的英文类别中选择，注意空格和拼写。"
            )
        class_ids = [name_to_id[name] for name in TARGET_NAMES]

    camera = cv2.VideoCapture(CAMERA_SOURCE)
    window = "YOLO11 - Object Detection"

    try:
        if not camera.isOpened():
            raise SystemExit(
                f"打不开摄像头：{CAMERA_SOURCE}\n"
                "请关闭 Windows 相机或会议软件，检查相机权限，"
                "或者把 CAMERA_SOURCE 从 0 改为 1。"
            )

        print("摄像头已打开。点击视频窗口，按 Q 或 Esc 退出。")

        while True:
            ok, frame = camera.read()
            if not ok or frame is None:
                print("没有读到画面，请检查摄像头连接。")
                break

            # frame 是摄像头当前拍到的一帧。
            result = model.predict(
                source=frame,
                classes=class_ids,    # None = 不筛选类别
                conf=CONFIDENCE,
                device="cpu",         # 不要求独立显卡
                verbose=False,
                save=False,          # 不保存照片或录像
            )[0]

            # 在画面上画出每个目标的方框、类别和置信度。
            cv2.imshow(window, result.plot())

            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), ord("Q"), 27):
                break
            if cv2.getWindowProperty(window, cv2.WND_PROP_VISIBLE) < 1:
                break

    finally:
        camera.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()