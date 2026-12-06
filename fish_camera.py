"""Local camera adapter. Importing this module needs only the standard library.

Camera is a single-owner API. A child process owns all native camera handles.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
from queue import Empty, SimpleQueue
from statistics import median
import subprocess
import sys
from threading import Lock, Thread
from time import monotonic

HERE = Path(__file__).resolve().parent


def camera_source(default):
    """An unset/blank override leaves the standalone he.CAMERA setting intact."""
    raw = os.getenv('FISH_CAMERA_SOURCE', '').strip()
    if not raw:
        return default
    return int(raw) if raw.isascii() and raw.isdecimal() else raw


class _Inbox:
    def __init__(self):
        self.messages = []
        self.lock = Lock()

    def put(self, message):
        with self.lock:
            if message['type'] == 'obs' and len(self.messages) >= 32:
                self.messages[:] = [m for m in self.messages if m['type'] != 'obs']
            self.messages.append(message)

    def take(self):
        with self.lock:
            out, self.messages = self.messages, []
        now = monotonic()
        return [m for m in out if m['type'] != 'obs' or now-m['captured_at'] <= .5]


class Camera:
    def __init__(self, debug=False):
        self.debug = bool(debug)
        self.proc = None
        self.inbox = _Inbox()
        self.controls = None
        self._cup = False
        self._status = ''
        self._closed = False

    def start(self):
        if self._closed:
            raise RuntimeError('Camera is closed')
        if self.proc is not None:
            if self.proc.poll() is None:
                return
            self.pause()
        self.inbox = _Inbox()
        args = ([sys.executable, '--worker'] if getattr(sys, 'frozen', False) else
                [sys.executable, '-X', 'utf8', '-u', str(Path(__file__).resolve()), '--worker'])
        if self.debug:
            args.append('--debug')
        try:
            self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=None, bufsize=0,
                                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except OSError as exc:
            self.inbox.put({'type':'error','message':f'无法启动摄像头子进程：{exc}'})
            return
        proc, inbox = self.proc, self.inbox
        self.controls = controls = SimpleQueue()

        def read_output():
            reported = False
            with proc.stdout as stream:
                for line in stream:
                    try:
                        msg = json.loads(line)
                        if msg.get('type') not in ('obs','cmd','error'):
                            raise ValueError('invalid message type')
                        inbox.put(msg)
                        reported |= bool(msg.get('fatal'))
                    except (AttributeError,ValueError,UnicodeError):
                        print('Ignored malformed camera-worker record',file=sys.stderr)
            if not reported:
                inbox.put({'type':'error','fatal':True,'message':'摄像头进程已退出，请检查设备。'})

        def write_controls():
            try:
                with proc.stdin as stream:
                    while True:
                        cmd = controls.get()
                        if cmd is None:
                            return
                        stream.write((json.dumps(cmd,ensure_ascii=True)+'\n').encode('ascii'))
            except (ValueError,OSError):
                pass

        Thread(target=read_output,daemon=True).start()
        Thread(target=write_controls,daemon=True).start()
        if self._cup:
            self._send('cup',True)
        if self._status:
            self._send('status',self._status)

    def _send(self,name,value):
        if self.controls is not None:
            self.controls.put((name,value))

    def set_status(self,text):
        text = str(text)[:180]
        if self.debug and text != self._status:
            self._status = text
            self._send('status',text)

    def calibrate(self,value):
        if value not in ('straight','down'):
            raise ValueError('calibration must be straight or down')
        if self.proc is None or self.proc.poll() is not None:
            self.inbox.put({'type':'error','message':'请先启动摄像头，再校准。'})
        else:
            self._send('calibrate',value)

    def want_cup(self,enabled):
        enabled = bool(enabled)
        if enabled != self._cup:
            self._cup = enabled
            self._send('cup',enabled)

    def poll(self):
        return self.inbox.take()

    def pause(self):
        self._cup = False
        self.inbox = _Inbox()  # Discard any old session's late frames/quit errors.
        proc, self.proc = self.proc,None
        if proc is None:
            return
        self._send('stop',True)
        self.controls.put(None)
        self.controls = None
        try:
            proc.wait(timeout=.2)
        except subprocess.TimeoutExpired:
            proc.kill()  # OS releases devices even when a native cap.read() hangs.
            proc.wait(timeout=1.0)

    def close(self):
        self.pause()
        self._closed = True


class _Calibration:
    def __init__(self):
        self.neutral = self.down = self.eyes = None
        self.mode = self.last = self.up = self.nod_up = None
        self.samples = []
        self.hint = 'C: straight, then D: down'

    def begin(self,mode):
        if mode == 'straight':
            self.neutral = self.eyes = None
        elif mode != 'down' or self.neutral is None:
            raise ValueError('请先完成平视校准。')
        self.down = self.up = self.nod_up = None
        self.mode = mode
        self.samples.clear()

    def update(self,t,metrics,threshold):
        gap = self.last is None or t-self.last>.5
        self.last = t
        if gap or metrics is None:
            self.samples.clear()
            self.up = self.nod_up = None
        if metrics is None:
            return None,None
        pose,le,re = metrics[:3]
        if self.mode:
            self.samples.append((t,pose,le,re))
            elapsed = t-self.samples[0][0]
            self.hint = f'{self.mode}: {min(elapsed,.6):.1f}/0.6s; {min(len(self.samples),4)}/4'
            if elapsed>=.6 and len(self.samples)>=4:
                p,l,r = (median(s[i] for s in self.samples) for i in (1,2,3))
                if self.mode=='straight':
                    self.neutral,self.eyes=p,(l,r)
                    self.hint='Straight OK. Look down and press D.'
                elif abs(p-self.neutral)>=.035:
                    self.down=p
                    self.hint='Calibrated. R: ask, Q: quit'
                else:
                    self.hint='Poses too similar: look down and retry D.'
                self.mode=None
                self.samples.clear()
        if self.down is None or self.mode:
            return None,None
        score = (pose-self.neutral)/(self.down-self.neutral)
        self.up = score < (.25 if self.up is False else .35)
        self.nod_up = score < (.14 if self.nod_up is False else .23)
        return self.up, le < self.eyes[0]*threshold and re < self.eyes[1]*threshold


CUP_CLASSES = ('cup', 'bottle', 'wine glass')
CUP_CONF = 0.15


class _Cups:
    def __init__(self,weights,error):
        self.weights,self.error=weights,error
        self.model=None
        self.disabled=False
        self.ready=False

    def detect(self,frame):
        if self.disabled:
            return None
        try:
            if self.model is None:
                if not self.weights.is_file():
                    raise FileNotFoundError(f'本地权重不存在：{self.weights.name}')
                from ultralytics import YOLO
                self.model=YOLO(str(self.weights))
                self.cup_ids=[i for i,name in self.model.names.items() if name in CUP_CLASSES]
                if not self.cup_ids:
                    raise RuntimeError('模型不含 cup/bottle/wine glass 类别')
            result=self.model.predict(frame,classes=self.cup_ids,device='cpu',save=False,
                                      verbose=False,conf=CUP_CONF)[0]
            self.ready=True
            boxes=result.boxes
            if boxes is None or len(boxes)==0:
                return []
            out=[]
            names=self.model.names
            for b in boxes:
                x,y,w,h=b.xywhn[0].tolist()
                cls_id=int(b.cls[0]); conf=float(b.conf[0])
                if not all(math.isfinite(v) for v in (x,y,w,h)) or not(0<=x<=1 and 0<=y<=1 and 0<w<=1 and 0<h<=1):
                    continue
                out.append({'class':names[cls_id],'box':[float(x),float(y),float(w),float(h)],'confidence':conf})
            return out
        except Exception as exc:
            self.disabled=True
            self.error(f'容器识别不可用（其他功能不受影响）：{exc}')
            return None


def _debug_key(key):
    return {ord('c'):{'name':'calibrate','value':'straight'},
            ord('d'):{'name':'calibrate','value':'down'},
            ord('r'):{'name':'ask'},ord('q'):{'name':'quit'},27:{'name':'quit'}}.get(
                ord(chr(key).lower()) if 65<=key<=90 else key)


def _worker(debug,emit):
    controls=SimpleQueue()
    def read_commands():
        try:
            with os.fdopen(os.dup(0),'rb',buffering=0) as src:
                for line in src:
                    controls.put(json.loads(line))
        finally:
            controls.put(('stop',True))
    # Load native libraries before starting the blocking Windows pipe reader.
    print('[摄像头 1/4] 正在加载视觉与人脸库……', file=sys.stderr, flush=True)
    import he
    cv2=he.cv2
    from fish_gaze import eye_features
    from fish_wave import Wave
    wave = Wave()
    hand_options = he.vision.HandLandmarkerOptions(base_options=he.mp_python.BaseOptions(
        model_asset_buffer=(HERE/'hand_landmarker.task').read_bytes()),
        running_mode=he.vision.RunningMode.VIDEO, num_hands=1)
    cal,cup_on,status=_Calibration(),False,''
    cups=_Cups(HERE/'yolo11n.pt',lambda msg:emit({'type':'error','message':msg}))
    print('[摄像头 2/4] 正在打开摄像头……', file=sys.stderr, flush=True)
    cap=cv2.VideoCapture(camera_source(he.CAMERA))
    try:
        if not cap.isOpened():
            raise RuntimeError('无法打开摄像头，请检查连接、占用和权限。')
        options=he.vision.FaceLandmarkerOptions(base_options=he.mp_python.BaseOptions(
            model_asset_buffer=he.model_bytes()),running_mode=he.vision.RunningMode.VIDEO,num_faces=2)
        print('[摄像头 3/4] 正在加载人脸模型……', file=sys.stderr, flush=True)
        with he.vision.FaceLandmarker.create_from_options(options) as detector, he.vision.HandLandmarker.create_from_options(hand_options) as hands:
            print('[摄像头 4/4] 等待第一帧画面……', file=sys.stderr, flush=True)
            Thread(target=read_commands,daemon=True).start()
            prev_stamp=-1
            while True:
                while True:
                    try: name,value=controls.get_nowait()
                    except Empty: break
                    if name=='stop': return
                    if name=='cup': cup_on=value
                    if name=='status': status=value
                    if name=='calibrate':
                        try: cal.begin(value)
                        except ValueError as exc: emit({'type':'error','message':str(exc)})
                ok,frame=cap.read()
                if not ok or frame is None:
                    raise RuntimeError('摄像头中断，请检查连接后重新启动感知。')
                t=monotonic()
                stamp=max(prev_stamp+1,int(t*1000))
                was_first = prev_stamp == -1
                prev_stamp=stamp
                rgb=cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)
                faces=detector.detect_for_video(he.mp.Image(image_format=he.mp.ImageFormat.SRGB,data=rgb),stamp).face_landmarks
                hand_result = hands.detect_for_video(he.mp.Image(image_format=he.mp.ImageFormat.SRGB,data=rgb),stamp)
                palm = hand_result.hand_landmarks
                direction = wave.feed((1-palm[0][9].x, palm[0][9].y) if palm else None, t)
                h,w=frame.shape[:2]
                metrics=he.face_metrics(faces[0],w,h) if len(faces)==1 else None
                pts=[(v.x*w,v.y*h) for v in faces[0]] if len(faces)==1 else []
                yaw=None
                if pts and he.distance(pts[234],pts[454])>=he.MIN_FACE_WIDTH:
                    a,b,n=pts[33],pts[263],pts[1]
                    dx,dy=b[0]-a[0],b[1]-a[1]
                    if dx*dx+dy*dy>1:
                        yaw=((n[0]-(a[0]+b[0])/2)*dx+(n[1]-(a[1]+b[1])/2)*dy)/(dx*dx+dy*dy)
                previous_cal = cal.mode
                up,closed=cal.update(t,metrics,he.EYE_CLOSED_RATIO)
                stage = 'streaming' if was_first else None
                if previous_cal and not cal.mode:
                    stage = ('calibrated_straight' if previous_cal == 'straight' else
                             'calibrated_down' if cal.down is not None else 'calibration_retry')
                cup=cups.detect(frame) if cup_on else None
                msg = dict(type='obs',captured_at=t,faces=len(faces),up=up,nod_up=cal.nod_up if up is not None else None,closed=closed,yaw=yaw)
                msg['gaze'] = eye_features(faces[0]) if len(faces)==1 else None
                if direction: msg['wave'] = direction
                if cup_on:
                    msg['cup_ready']=bool(cups.ready)
                    msg['cups']=cup if isinstance(cup,list) else []
                if stage: msg['camera_stage'] = stage
                emit(msg)
                if debug:
                    for i in he.LEFT_EYE+he.RIGHT_EYE if pts else ():
                        cv2.circle(frame,tuple(map(int,pts[i])),2,(0,255,255),-1)
                    he.draw_text(frame,[cal.hint,f'faces: {len(faces)}    up: {up}    closed: {closed}',
                                        f'cup: {cup}    yaw: {yaw:.2f}' if yaw is not None else f'cup: {cup}',
                                        f'Eye ratio L/R: {metrics[1]:.2f}/{metrics[2]:.2f}' if metrics else 'Eyes: unknown'])
                    cv2.imshow('Fish camera',frame)
                    if status:
                        cv2.setWindowTitle('Fish camera','Fish camera | '+status)
                    key=_debug_key(cv2.waitKey(1)&255)
                    if cv2.getWindowProperty('Fish camera',cv2.WND_PROP_VISIBLE)<1:
                        key={'name':'quit'}
                    if key: emit({'type':'cmd',**key})
    finally:
        cap.release()
        if debug: cv2.destroyAllWindows()


def _child_main():
    # Keep an explicit protocol writer, move native/Win32 stdio to stderr *before*
    # importing cv2/MediaPipe/torch. The parent's frontend pipe is never inherited.
    with os.fdopen(os.dup(1),'w',encoding='utf-8',buffering=1) as protocol:
        os.dup2(2,1)
        if os.name=='nt':
            import ctypes,msvcrt
            ctypes.windll.kernel32.SetStdHandle(-11,ctypes.c_void_p(msvcrt.get_osfhandle(2)))
        def emit(obj):
            protocol.write(json.dumps(obj,ensure_ascii=False,allow_nan=False)+'\n')
        try:
            _worker('--debug' in sys.argv,emit)
        except Exception as exc:
            emit({'type':'error','fatal':True,'message':f'摄像头工作进程：{exc}'})
            return 1
    return 0


if __name__=='__main__':
    if '--worker' not in sys.argv:
        raise SystemExit('请使用大肥鱼.py 启动后端。')
    raise SystemExit(_child_main())
