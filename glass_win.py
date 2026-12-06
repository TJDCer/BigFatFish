"""Windows 逐像素透明窗口：把 PIL 渲染的 RGBA 图像直接交给系统合成。

Tk 本身只能整窗半透明或色键抠像，画不出玻璃质感，边缘还会有色键毛边。这里让 Tk 窗口
继续负责鼠标/键盘事件，画面由 UpdateLayeredWindow 提供；alpha 为 0 的像素会让点击穿透。
"""
import ctypes
import sys
from ctypes import wintypes as wt

IS_WIN = sys.platform == 'win32'
GWL_EXSTYLE, WS_EX_LAYERED, ULW_ALPHA, GA_ROOT = -20, 0x80000, 2, 2


class _Blend(ctypes.Structure):
    _fields_ = [('op', ctypes.c_ubyte), ('flags', ctypes.c_ubyte),
                ('alpha', ctypes.c_ubyte), ('fmt', ctypes.c_ubyte)]


class _BmpInfo(ctypes.Structure):
    _fields_ = [('size', wt.DWORD), ('w', wt.LONG), ('h', wt.LONG), ('planes', wt.WORD),
                ('bits', wt.WORD), ('comp', wt.DWORD), ('img', wt.DWORD), ('xp', wt.LONG),
                ('yp', wt.LONG), ('used', wt.DWORD), ('imp', wt.DWORD)]


class _Rect(ctypes.Structure):
    _fields_ = [('l', wt.LONG), ('t', wt.LONG), ('r', wt.LONG), ('b', wt.LONG)]


class _MonInfo(ctypes.Structure):
    _fields_ = [('size', wt.DWORD), ('mon', _Rect), ('work', _Rect), ('flags', wt.DWORD)]


if IS_WIN:
    u32 = ctypes.WinDLL('user32', use_last_error=True)
    g32 = ctypes.WinDLL('gdi32', use_last_error=True)
    u32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    u32.GetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int]
    u32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    u32.SetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_ssize_t]
    u32.GetDC.restype = wt.HDC
    u32.GetDC.argtypes = [wt.HWND]
    u32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
    u32.GetAncestor.restype = wt.HWND
    u32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
    u32.MonitorFromWindow.restype = wt.HANDLE
    u32.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
    u32.GetMonitorInfoW.argtypes = [wt.HANDLE, ctypes.POINTER(_MonInfo)]
    u32.UpdateLayeredWindow.argtypes = [
        wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT), ctypes.POINTER(wt.SIZE), wt.HDC,
        ctypes.POINTER(wt.POINT), wt.COLORREF, ctypes.POINTER(_Blend), wt.DWORD]
    g32.CreateCompatibleDC.restype = wt.HDC
    g32.CreateCompatibleDC.argtypes = [wt.HDC]
    g32.CreateDIBSection.restype = wt.HBITMAP
    g32.CreateDIBSection.argtypes = [wt.HDC, ctypes.POINTER(_BmpInfo), wt.UINT,
                                     ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD]
    g32.SelectObject.restype = wt.HGDIOBJ
    g32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
    g32.DeleteObject.argtypes = [wt.HGDIOBJ]
    g32.DeleteDC.argtypes = [wt.HDC]


def system_dark():
    """Windows 应用外观是否为深色。读不到时按浅色处理。"""
    if sys.platform != 'win32':
        return False
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize')
        return winreg.QueryValueEx(key, 'AppsUseLightTheme')[0] == 0
    except OSError:
        return False


def enable_dpi_awareness():
    """必须在创建 Tk 之前调用，否则系统会把整个窗口位图拉伸，文字发虚。"""
    if not IS_WIN:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (OSError, AttributeError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (OSError, AttributeError):
            pass


def virtual_screen():
    """所有显示器合并后的区域 (left, top, right, bottom)。"""
    if not IS_WIN:
        return 0, 0, 1920, 1080
    g = ctypes.windll.user32.GetSystemMetrics
    left, top, w, h = g(76), g(77), g(78), g(79)
    return left, top, left + w, top + h


def primary_work_area():
    """主显示器去掉任务栏后的区域，用来决定首次出现的位置。"""
    if IS_WIN:
        rect = _Rect()
        if ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(rect), 0):
            return rect.l, rect.t, rect.r, rect.b
    return 0, 0, 1920, 1040


def dpi_scale():
    try:
        return max(1.0, ctypes.windll.user32.GetDpiForSystem() / 96)
    except (OSError, AttributeError):
        return 1.0


class LayeredWindow:
    """把一个已存在的 Tk 顶层窗口改造成逐像素透明窗口。"""

    def __init__(self, root):
        root.update_idletasks()
        child = root.winfo_id()
        self.hwnd = u32.GetAncestor(child, GA_ROOT) or child
        style = u32.GetWindowLongPtrW(self.hwnd, GWL_EXSTYLE)
        u32.SetWindowLongPtrW(self.hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED)
        self.screen_dc = u32.GetDC(None)
        self.mem_dc = g32.CreateCompatibleDC(self.screen_dc)
        self.bitmap = self.old = None
        self.bits = ctypes.c_void_p()
        self.size = (0, 0)

    def _free(self):
        if self.bitmap:
            g32.SelectObject(self.mem_dc, self.old)
            g32.DeleteObject(self.bitmap)
            self.bitmap = self.old = None

    def _alloc(self, w, h):
        self._free()
        info = _BmpInfo(ctypes.sizeof(_BmpInfo), w, -h, 1, 32, 0, w * h * 4, 0, 0, 0, 0)
        self.bits = ctypes.c_void_p()
        self.bitmap = g32.CreateDIBSection(self.screen_dc, ctypes.byref(info), 0,
                                           ctypes.byref(self.bits), None, 0)
        self.old = g32.SelectObject(self.mem_dc, self.bitmap)
        self.size = (w, h)

    def present(self, image, x=None, y=None, opacity=255):
        """image 为非预乘 RGBA；x、y 为屏幕坐标，省略则保持窗口当前位置。"""
        w, h = image.size
        if (w, h) != self.size:
            self._alloc(w, h)
        data = image.convert('RGBa').tobytes('raw', 'BGRa')
        ctypes.memmove(self.bits, data, len(data))
        pos = None if x is None else wt.POINT(int(x), int(y))
        blend = _Blend(0, 0, max(0, min(255, int(opacity))), 1)
        ok = u32.UpdateLayeredWindow(
            self.hwnd, self.screen_dc, ctypes.byref(pos) if pos else None,
            ctypes.byref(wt.SIZE(w, h)), self.mem_dc, ctypes.byref(wt.POINT(0, 0)), 0,
            ctypes.byref(blend), ULW_ALPHA)
        return bool(ok)

    def work_area(self):
        """窗口所在显示器的可用区域（避开任务栏），返回 (left, top, right, bottom)。"""
        info = _MonInfo(ctypes.sizeof(_MonInfo))
        mon = u32.MonitorFromWindow(self.hwnd, 2)
        if mon and u32.GetMonitorInfoW(mon, ctypes.byref(info)):
            return info.work.l, info.work.t, info.work.r, info.work.b
        return 0, 0, u32.GetSystemMetrics(0), u32.GetSystemMetrics(1)

    def close(self):
        self._free()
        g32.DeleteDC(self.mem_dc)
        u32.ReleaseDC(None, self.screen_dc)
