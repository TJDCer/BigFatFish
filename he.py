from collections import deque
from math import hypot
from pathlib import Path
from statistics import median
from time import monotonic

import cv2
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision


# ---------- 配置：第一次只需关注 CAMERA ----------
CAMERA = "http://192.168.4.1:81/stream"  # ESP32-CAM；换回电脑摄像头时改为 0
WINDOW_SECONDS = 30         # 抬头率的滚动统计窗口
CALIB_SECONDS = 2.0         # 每次校准保持姿势的时间
MIN_FACE_WIDTH = 90         # 单位：像素。脸太小，不估算眼睛和姿态
EYE_CLOSED_RATIO = 0.60     # 相对个人自然睁眼基准；不是医学阈值
# ------------------------------------------------

MODEL = Path(__file__).resolve().with_name("face_landmarker.task")


def model_bytes():
    """以字节形式交给 MediaPipe。新版原生层打不开含中文的路径，而本项目目录名就带中文。"""
    return MODEL.read_bytes()

# 每组依次为：眼角、上眼睑两点、另一眼角、下眼睑两点。
# L/R 指被拍摄者自己的左/右，不是画面左/右。
LEFT_EYE = (362, 385, 387, 263, 373, 380)
RIGHT_EYE = (33, 160, 158, 133, 153, 144)


def distance(a, b):
    return hypot(a[0] - b[0], a[1] - b[1])


def eye_ratio(points, indices):
    """上下眼睑间距 / 眼宽；越小，眼睑越接近。"""
    a, b, c, d, e, f = (points[i] for i in indices)
    return (distance(b, f) + distance(c, e)) / (
        2.0 * max(distance(a, d), 1.0)
    )


def face_metrics(landmarks, width, height):
    """返回 (头部姿态代理值, 左眼开度, 右眼开度, 像素关键点) 或 None。"""
    pts = [(p.x * width, p.y * height) for p in landmarks]
    if distance(pts[234], pts[454]) < MIN_FACE_WIDTH:
        return None

    # 用眼角连线定义脸自己的水平轴，减少轻微歪头的影响。
    a, b = pts[33], pts[263]
    span = distance(a, b)
    if span < 1:
        return None
    ux, uy = (b[0] - a[0]) / span, (b[1] - a[1]) / span
    vx, vy = -uy, ux
    if vy < 0:
        vx, vy = -vx, -vy

    eye_mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    mouth_mid = (
        (pts[61][0] + pts[291][0]) / 2,
        (pts[61][1] + pts[291][1]) / 2,
    )

    def project(p, axis_x, axis_y):
        return (p[0] - eye_mid[0]) * axis_x + (p[1] - eye_mid[1]) * axis_y

    # 鼻子横向偏离太多，表明侧脸明显，跳过这一帧。
    if abs(project(pts[1], ux, uy)) > 0.28 * span:
        return None

    eye_to_mouth = project(mouth_mid, vx, vy)
    if eye_to_mouth < 5:
        return None

    # 这是二维相对位置，不是角度。用“平视”和“低头”两次校准，
    # 而不是假定每个人、每个摄像头都有相同的固定阈值。
    pose = project(pts[1], vx, vy) / eye_to_mouth
    return pose, eye_ratio(pts, LEFT_EYE), eye_ratio(pts, RIGHT_EYE), pts


def draw_text(frame, lines):
    for i, text in enumerate(lines):
        y = 26 + 25 * i
        cv2.putText(frame, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX,
                    0.56, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(frame, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX,
                    0.56, (100, 255, 170), 1, cv2.LINE_AA)


def main():
    if not MODEL.is_file():
        raise SystemExit(f"缺少模型：{MODEL}\n请把 face_landmarker.task 放到脚本旁。")

    options = vision.FaceLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_buffer=model_bytes()),
        running_mode=vision.RunningMode.VIDEO,
        num_faces=2,  # 检出多人时不统计，避免交替取到不同的人
    )

    from eye_monitor import Monitor
    monitor = Monitor()
    neutral = down = eye_base = None
    calibration = None
    samples = []
    cal_start = None
    history = deque()  # (起始时间, 结束时间, 是否抬头)
    prev_t = prev_state = None
    last_stamp = -1
    tip = "Look straight, eyes open. Press C to calibrate."

    cap = cv2.VideoCapture(CAMERA)
    try:
        if not cap.isOpened():
            raise SystemExit("打不开摄像头。请关闭其他相机程序，或将 CAMERA 改成 1。")

        with vision.FaceLandmarker.create_from_options(options) as detector:
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                t = monotonic()
                stamp = max(last_stamp + 1, int(t * 1000))
                last_stamp = stamp
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                faces = detector.detect_for_video(image, stamp).face_landmarks
                h, w = frame.shape[:2]
                m = face_metrics(faces[0], w, h) if len(faces) == 1 else None

                head = left = right = "UNKNOWN"
                state = None

                if m is not None:
                    pose, le, re, pts = m
                    for j in LEFT_EYE + RIGHT_EYE:
                        cv2.circle(frame, tuple(map(int, pts[j])), 2, (0, 255, 255), -1)

                    if calibration is not None:
                        if cal_start is None:
                            cal_start = t
                        samples.append((pose, le, re))
                        if t - cal_start >= CALIB_SECONDS and len(samples) >= 6:
                            p = median(s[0] for s in samples)
                            if calibration == "straight":
                                neutral = p
                                eye_base = (median(s[1] for s in samples),
                                            median(s[2] for s in samples))
                                tip = "Now lower your head comfortably. Press D."
                            elif abs(p - neutral) < 0.035:
                                tip = "Poses too similar. Lower head more, press D again."
                            else:
                                down = p
                                tip = "Ready. C: recalibrate   Q: quit"
                            calibration = None
                            samples.clear()
                            cal_start = None

                    if eye_base is not None and calibration is None:
                        left = "CLOSED" if le < eye_base[0] * EYE_CLOSED_RATIO else "OPEN"
                        right = "CLOSED" if re < eye_base[1] * EYE_CLOSED_RATIO else "OPEN"

                    if down is not None and calibration is None:
                        # score=0 接近平视，score=1 接近校准时的低头。
                        score = (pose - neutral) / (down - neutral)
                        # 双阈值：轻微低头即可进入，明显回正才退出。
                        threshold = 0.25 if prev_state is False and prev_t is not None and t - prev_t <= 0.5 else 0.35
                        state = score < threshold
                        head = "UP / LEVEL" if state else "DOWN"

                elif calibration is not None:
                    # 校准要求连续看到同一个人的有效正脸。
                    samples.clear()
                    cal_start = None

                # 只累计相邻有效观测之间的时间；看不见脸或长时间卡顿不算。
                if (prev_t is not None and prev_state is not None
                        and state is not None and 0 < t - prev_t <= 0.5):
                    history.append((prev_t, t, prev_state))
                prev_t, prev_state = t, state
                cutoff = t - WINDOW_SECONDS
                while history and history[0][1] <= cutoff:
                    history.popleft()

                valid = up = 0.0
                for start, end, was_up in history:
                    seconds = end - max(start, cutoff)
                    valid += seconds
                    if was_up:
                        up += seconds
                rate = f"{100 * up / valid:.0f}%" if valid >= 1.0 else "--"

                message = tip
                if calibration is not None:
                    elapsed = 0 if cal_start is None else t - cal_start
                    message = f"Hold {calibration}: {elapsed:.1f}/{CALIB_SECONDS:.1f}s"
                draw_text(frame, [
                    f"Head: {head}",
                    f"Left eye: {left}    Right eye: {right}",
                    f"Head-up rate ({WINDOW_SECONDS}s): {rate}    Valid: {valid:.1f}s",
                    *monitor.update(t,
                                    None if 'UNKNOWN' in (left, right) else left == right == 'CLOSED',
                                    None if state is None else not state),
                    message,
                ])
                cv2.imshow("Head and eyes", frame)
                key = cv2.waitKey(1) & 0xFF
                if key in (ord("q"), ord("Q"), 27):
                    break
                if key in (ord("m"), ord("M")):
                    monitor.toggle()
                if key in (ord("c"), ord("C")):
                    previous_mode = monitor.mode
                    monitor = Monitor()
                    monitor.mode = previous_mode
                    neutral = down = eye_base = None
                    calibration = "straight"
                    samples.clear()
                    cal_start = None
                    history.clear()
                    prev_state = None
                elif key in (ord("d"), ord("D")) and neutral is not None:
                    down = None
                    calibration = "down"
                    samples.clear()
                    cal_start = None
                    history.clear()
                    prev_state = None
    finally:
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()