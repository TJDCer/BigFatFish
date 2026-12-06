"""Frozen application entry: keep GUI and piped workers in separate processes."""
import sys
import runpy
from pathlib import Path

if __name__ == '__main__':
    if '--worker' in sys.argv:
        from fish_camera import _child_main
        raise SystemExit(_child_main())
    if '--backend' in sys.argv:
        sys.argv.remove('--backend')
        runpy.run_path(str(Path(__file__).with_name('大肥鱼.py')),run_name='__main__')
    else:
        if sys.platform == 'win32' and '--smoke-test' not in sys.argv:
            import ctypes
            window = ctypes.windll.kernel32.GetConsoleWindow()
            if window: ctypes.windll.user32.ShowWindow(window,0)
        runpy.run_path(str(Path(__file__).with_name('摄像头桌宠.py')),run_name='__main__')
