"""Robot：R 手动询问；C/D 校准；Q 退出。复用 he 的视觉指标。"""
from math import ceil
from statistics import median
from time import monotonic

ASK_SECONDS = 3
REST_SECONDS = 20
AUTO_COOLDOWN = 60


class Dialogue:
    def __init__(self):
        self.phase = 'idle'
        self.deadline = self.auto_after = 0
        self.step = 0
        self.since = self.last = None

    def ask(self, t, manual=False):
        if self.phase != 'idle' or (not manual and t < self.auto_after):
            return
        self.phase, self.deadline = 'ask', t + ASK_SECONDS
        self.step, self.since, self.last = 0, None, None
        self.auto_after = self.deadline + AUTO_COOLDOWN

    def tick(self, t, up):
        if self.phase == 'idle':
            return
        if t >= self.deadline:
            self.phase = 'idle'
            return
        if self.phase == 'rest':
            return
        if up is None or (self.last is not None and t-self.last > .5):
            self.step, self.since = 0, None
        self.last = t
        if up is not (True, False, True)[self.step]:
            self.since = None
            return
        if self.since is None:
            self.since = t
        elif t-self.since >= .12:  # 每一步必须短暂稳定，不让单帧抖动冒充点头
            self.step += 1
            self.since = None
            if self.step == 3:
                self.phase, self.deadline = 'rest', t + REST_SECONDS
                self.auto_after = self.deadline + AUTO_COOLDOWN


def main():
    import tkinter as tk
    from PIL import Image, ImageTk
    import he
    from eye_monitor import Monitor
    cv2 = he.cv2
    cap = cv2.VideoCapture(he.CAMERA)
    if not cap.isOpened():
        cap.release()
        raise SystemExit('无法打开摄像头，请先关闭其他摄像头程序。')
    root = tk.Tk()
    root.title('Robot')
    text = tk.StringVar(value='正在启动摄像头……')
    tk.Label(root, textvariable=text, font=('Microsoft YaHei', 16), justify='center').pack()
    image = tk.Label(root)
    image.pack()
    dialogue, monitor = Dialogue(), Monitor()
    neutral = low = eyes = cal = last_t = up = None
    samples = []
    stamp = -1
    debug = tk.StringVar(value='调试：等待画面')
    tk.Label(root, textvariable=debug).pack()
    from robot_activity import Activity
    activity = Activity()
    status = tk.StringVar(value='行为：等待画面')
    tk.Label(root, textvariable=status, font=('Microsoft YaHei', 14)).pack()
    hint = '自然平视按 C；每个姿势保持约 0.6 秒。'

    def key(event):
        nonlocal cal, neutral, low, eyes, hint, monitor, dialogue, up
        k = event.keysym.lower()
        if k in ('q', 'escape'):
            root.quit()
        elif k == 'r' and not cal:
            dialogue.ask(monotonic(), manual=True)
        elif k == 'c' or (k == 'd' and neutral is not None):
            cal = k
            samples.clear()
            low = up = None
            if k == 'c':
                neutral = eyes = None
            monitor, dialogue = Monitor(), Dialogue()

    root.bind('<KeyPress>', key)
    root.protocol('WM_DELETE_WINDOW', root.quit)
    options = he.vision.FaceLandmarkerOptions(base_options=he.mp_python.BaseOptions(model_asset_path=str(he.MODEL)), running_mode=he.vision.RunningMode.VIDEO, num_faces=2)
    try:
        with he.vision.FaceLandmarker.create_from_options(options) as detector:
            def update():
                nonlocal stamp, neutral, low, eyes, cal, hint, up, last_t
                ok, frame = cap.read()
                if not ok:
                    text.set('摄像头已断开，请退出后检查连接。')
                    return
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                t = monotonic()
                stamp = max(stamp+1, int(t*1000))
                faces = detector.detect_for_video(he.mp.Image(image_format=he.mp.ImageFormat.SRGB, data=rgb), stamp).face_landmarks
                m = he.face_metrics(faces[0], frame.shape[1], frame.shape[0]) if len(faces)==1 else None
                yaw = None
                if len(faces) == 1:
                    h,w = frame.shape[:2]
                    pts = [(v.x*w, v.y*h) for v in faces[0]]
                    for j in he.LEFT_EYE + he.RIGHT_EYE:
                        cv2.circle(rgb, tuple(map(int, pts[j])), 2, (255,255,0), -1)
                    a,b = pts[33],pts[263]
                    dx,dy = b[0]-a[0], b[1]-a[1]
                    if he.distance(pts[234],pts[454]) >= he.MIN_FACE_WIDTH and dx*dx+dy*dy > 1:
                        yaw = ((pts[1][0]-(a[0]+b[0])/2)*dx + (pts[1][1]-(a[1]+b[1])/2)*dy)/(dx*dx+dy*dy)
                if cal:
                    if not m or (last_t is not None and t-last_t>.5): samples.clear()
                    if m:
                        samples.append((t,*m[:3]))
                        if t-samples[0][0]>=0.6 and len(samples)>=4:
                            p,l,r = (median(s[i] for s in samples) for i in (1,2,3))
                            if cal=='c':
                                neutral, eyes = p,(l,r)
                                hint = '自然低头看键盘，保持脸可见，按 D 校准。'
                            elif abs(p-neutral)>=.035:
                                low = p
                                hint = '准备好了。按 R，让 Robot 问你一个问题。'
                            else: hint = '两种姿势太接近，请自然低头后再按 D。'
                            cal = None
                closed = None
                if m and low is not None and not cal:
                    p,l,r,_ = m
                    threshold = .25 if up is False and last_t is not None and t-last_t<=.5 else .35
                    up = (p-neutral)/(low-neutral)<threshold
                    closed = l<eyes[0]*he.EYE_CLOSED_RATIO and r<eyes[1]*he.EYE_CLOSED_RATIO
                else: up = None
                last_t = t
                count = monitor.count
                monitor.update(t,closed,None if up is None else not up)
                dialogue.tick(t, up if closed is False else None)
                eye_seconds = None if closed is None else (max(.0001, monitor.closed_s) if closed else 0.)
                label = activity.update(t,len(faces),yaw if not cal else None,up,eye_seconds)
                status.set('当前行为：' + ('校准中' if cal else label))
                if monitor.count>count:
                    dialogue.ask(t)
                if dialogue.phase=='ask':
                    guide = ('先平视','轻轻低头','再抬头')[dialogue.step] if low is not None else '请先按 C、D 校准后再演示点头'
                    msg = f'要休息一下吗？点头确认。\n{guide}　{max(0,dialogue.deadline-t):.1f} 秒'
                elif dialogue.phase=='rest':
                    msg = f'好，休息一下。\n还剩 {ceil(dialogue.deadline-t)} 秒'
                elif cal: msg = f'保持姿势：{min(.6,t-samples[0][0]) if samples else 0:.1f}/0.6 秒｜有效帧 {min(len(samples),4)}/4'
                else: msg = hint
                pose_label = '未知' if up is None else ('平视' if up else '低头')
                eye_label = '未知' if closed is None else ('双眼闭合' if closed else '非双眼闭合')
                progress = f'｜点头 {dialogue.step}/3' if dialogue.phase == 'ask' else ''
                readings = ('左眼 %.2f｜右眼 %.2f' % (m[1],m[2])) if m else '眼部开度未知'
                yaw_text = f'{yaw:+.2f}' if yaw is not None else '--'
                debug.set(f'人脸 {len(faces)}｜头姿 {pose_label}｜{eye_label}｜连续闭眼 {monitor.closed_s:.1f}s{progress}\n{readings}｜左右偏移 {yaw_text}')
                text.set(msg)
                im = Image.fromarray(rgb)
                im.thumbnail((800,520))
                photo = ImageTk.PhotoImage(im)
                image.configure(image=photo)
                image.image = photo
                root.after(10, update)
            root.after(0, update)
            root.mainloop()
    finally:
        cap.release()
        root.destroy()


if __name__=='__main__':
    main()
