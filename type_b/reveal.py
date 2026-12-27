"""Reveal the left column without resizing or relaying out the tray popup."""
import ctypes as c
from ctypes import wintypes as w
import time

user = c.WinDLL("user32", use_last_error=True)
gdi = c.WinDLL("gdi32", use_last_error=True)
user.GetParent.restype = w.HWND
user.SetWindowRgn.argtypes = (w.HWND, w.HRGN, w.BOOL)
gdi.CreateRectRgn.restype = w.HRGN
gdi.CreateRoundRectRgn.restype = w.HRGN
gdi.DeleteObject.argtypes = (w.HANDLE,)


def ease_out(progress):
    """CSS cubic-bezier(.2,.8,.2,1) with time on the x axis."""
    if progress <= 0 or progress >= 1:
        return progress
    lo, hi = 0., 1.
    for _ in range(15):
        t = (lo + hi) / 2
        if t * (.6 - .6*t + t*t) < progress:
            lo = t
        else:
            hi = t
    return t * (2.4 - 1.8*t + .4*t*t)


class Reveal:
    def __init__(self, root):
        self.root = root
        self.timer = None
        self.fraction = 0.
        self.bounds = None

    def cancel(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None

    def clear(self):
        self.cancel()
        if self.bounds:
            user.SetWindowRgn(self.bounds[0], None, True)
            self.bounds = None

    def layout(self, width, height, extra, expanded, radius=0):
        handle = user.GetParent(w.HWND(self.root.winfo_id()))
        bounds = (handle, width, height, extra)
        if self.bounds != bounds or self.radius != radius:
            self.radius = radius
            self.bounds = bounds
            self.last_left = None
            if self.timer is None:
                self.fraction = float(expanded)
            self.paint()

    def paint(self):
        handle, width, height, extra = self.bounds
        left = round(extra*(1-self.fraction))
        previous = self.last_left
        if previous == left:
            return
        diameter = 2*self.radius
        region = (gdi.CreateRoundRectRgn(left, 0, width+1, height+1, diameter, diameter)
                  if diameter else gdi.CreateRectRgn(left, 0, width, height))
        # On success Windows owns the region, including when the window closes.
        if not region or not user.SetWindowRgn(handle, region, previous is None):
            if region:
                gdi.DeleteObject(region)
            user.SetWindowRgn(handle, None, True)
            self.last_left = None
            return
        self.last_left = left
        if previous is not None and left < previous:
            # Invalidate only the newly exposed strip, including child controls.
            strip = w.RECT(left, 0, previous+self.radius, height)
            user.RedrawWindow(w.HWND(handle), c.byref(strip), None, 0x181)

    def toggle(self, expanded, reduced):
        self.cancel()
        start = time.monotonic()
        initial, target = self.fraction, float(expanded)
        duration = 0 if reduced else .18*abs(target-initial)

        def step():
            self.timer = None
            progress = min(1., (time.monotonic()-start)/duration) if duration else 1.
            self.fraction = initial+(target-initial)*ease_out(progress)
            self.paint()
            if progress < 1:
                self.timer = self.root.after(12, step)
        step()
