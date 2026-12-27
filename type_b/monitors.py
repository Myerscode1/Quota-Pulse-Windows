"""Windows virtual desktop coordinates, including negative origins."""
import ctypes as c
from ctypes import wintypes as w


class Display(c.Structure):
    _fields_ = [('size', w.DWORD), ('monitor', w.RECT), ('work', w.RECT),
                ('flags', w.DWORD), ('device', w.WCHAR * 32)]


user = c.WinDLL('user32', use_last_error=True)
callback = c.WINFUNCTYPE(w.BOOL, w.HANDLE, w.HDC, c.POINTER(w.RECT), w.LPARAM)
user.MonitorFromPoint.argtypes = [w.POINT, w.DWORD]
user.MonitorFromWindow.argtypes = [w.HWND, w.DWORD]
user.MonitorFromPoint.restype = user.MonitorFromWindow.restype = w.HANDLE
user.GetMonitorInfoW.argtypes = [w.HANDLE, c.POINTER(Display)]
user.EnumDisplayMonitors.argtypes = [w.HDC, c.POINTER(w.RECT), callback, w.LPARAM]


def _info(handle):
    d = Display()
    d.size = c.sizeof(d)
    if not handle or not user.GetMonitorInfoW(handle, c.byref(d)):
        d.monitor = w.RECT(0, 0, user.GetSystemMetrics(0), user.GetSystemMetrics(1))
        d.work = d.monitor
        user.SystemParametersInfoW(48, 0, c.byref(d.work), 0)
        d.flags = 1
    return d


def at(x, y):
    return _info(user.MonitorFromPoint(w.POINT(int(x), int(y)), 2))


def for_window(hwnd):
    return _info(user.MonitorFromWindow(hwnd, 2))


def screens():
    items = []

    @callback
    def collect(handle, dc, rect, data):
        items.append(_info(handle))
        return True

    user.EnumDisplayMonitors(None, None, collect, 0)
    return sorted(items, key=lambda d: (d.monitor.left, d.monitor.top))


def clamp(work, x, y, width, height):
    return (max(work.left, min(int(x), work.right - width)),
            max(work.top, min(int(y), work.bottom - height)))
