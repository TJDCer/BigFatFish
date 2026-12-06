# Camera adapter (internal Python API)

`fish_camera.Camera` is imported without OpenCV, torch, MediaPipe, Tk, model files or camera access. The camera mode explicitly calls `start()`; the capture process imports `he` and the vision stack only after redirecting Python and native diagnostics to stderr. The replay runner should not start a camera.

```python
from fish_camera import Camera
cam = Camera(debug=True)
cam.start()                     # no wait for device/model initialization
cam.calibrate('straight')       # hold ~0.6 s, at least four valid frames
# after completion: cam.calibrate('down')
# on cup invitation: cam.want_cup(True); on expiry/cancel/success: cam.want_cup(False)
# backend loop: process cam.poll() and service your own clock even when it returns []
# optional: cam.set_status('疑似读书')   # debug window title
# cam.pause()                   # discards pending frames and releases device
# cam.start()                   # new session; recalibrate straight and down
# cam.close()                   # final, safe to call repeatedly
```

Methods are called by one owner thread. Calibrating with an unknown stage raises `ValueError`; camera/calibration/device failures are otherwise delivered through `poll()`. `start()` after `close()` raises `RuntimeError`. Pause/close ask the worker to exit, wait at most 200 ms for cooperative shutdown, then kill a blocked native process and wait up to 1 second for OS cleanup. `poll()` does not read from a blocking pipe or run inference. It discards stale (>0.5 s) observations. Its private messages are not public frontend events:

- `{'type':'obs','captured_at':monotonic_seconds,'faces':0|1|2, 'up':True|False|None,'closed':True|False|None,'yaw':number|None,'cup':[x,y]|None}`. `faces=2` means two or more detectable faces. `up` and `closed` are unknown before calibration or if the image is unsuitable. `closed` means **both** eyes closed. Cup center normalized to the unmirrored input, origin upper-left; multiple cups are treated as ambiguous. `captured_at` is only for adapter/transport freshness, not a relative replay timestamp.
- `{'type':'error','message':'...'}`; `fatal:True` means the camera worker stopped, **not** that the backend/focus timer must exit. Model/device errors remain isolated. If local `yolo11n.pt` is missing, cup inference reports a nonfatal error once per capture session, with no automatic download; other observations continue. Cup loading/inference is on demand. On slow CPUs it can temporarily reduce observation FPS; deadlines never wait for it.
- Debug keys emit backend *requests*, not direct consent: `C/D -> {'type':'cmd','name':'calibrate','value':'straight'|'down'}`, `R -> name='ask'`, `Q/Esc` or closing the debug window -> `name='quit'`. Window shows live frames, ratios, calibration progress, yaw and yellow eye dots. Keep existing debug/desktop camera programs closed when using this worker.

Run `python -B -m unittest -v test_fish_camera`. Tests use mocked geometry/vision and a synthetic real child process; they do not verify live calibration quality, real model latency, camera placement, cup detection accuracy or debug-window platform compatibility. No frame, face image or landmark vector is recorded.
