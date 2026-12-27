"""Per-pixel alpha on the existing Tk wrapper. Keep Tk's input and menu bindings."""
import ctypes as c
from contextlib import contextmanager
from ctypes import wintypes as w
import struct
from math import hypot

from type_b.sprites import W, H
from type_b.pet_ui import Eye, eye_strip

# The authored wall is ten pixels inside each edge of the peek frames.
# Only the fingertips extend beyond it. Keep the window on its own monitor.
WALL_INSET = 10

user = c.WinDLL("user32", use_last_error=True)
gdi = c.WinDLL("gdi32", use_last_error=True)
ptr = c.c_void_p
user.SetThreadDpiAwarenessContext.argtypes = [ptr]
user.SetThreadDpiAwarenessContext.restype = ptr


@contextmanager
def physical_coordinates():
    """Use unscaled display pixels only for native window measurements and moves."""
    previous = user.SetThreadDpiAwarenessContext(ptr(-4))
    if not previous:
        raise c.WinError(c.get_last_error())
    try:
        yield
    finally:
        user.SetThreadDpiAwarenessContext(previous)


for fn in (gdi.CreateCompatibleDC, gdi.CreateDIBSection, gdi.CreateSolidBrush, gdi.SelectObject,
           gdi.CreateFontW, gdi.CreateRoundRectRgn, user.GetParent, user.MonitorFromWindow):
    fn.restype = ptr


class MonitorInfo(c.Structure):
    _fields_ = [("size", w.DWORD), ("monitor", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]


def place_popup(window, x, y, radius=0):
    """Place a Tk toplevel in signed monitor coordinates without taking focus."""
    def move(event=None):
        if event is None or event.widget is window:
            hwnd = ptr(user.GetParent(ptr(window.winfo_id())))
            if radius:
                region = ptr(gdi.CreateRoundRectRgn(0,0,window.winfo_reqwidth()+1,
                                                     window.winfo_reqheight()+1,2*radius,2*radius))
                if region and not user.SetWindowRgn(hwnd,region,True):
                    gdi.DeleteObject(region)
            user.SetWindowPos(hwnd, None, *window.overlay_xy, 0, 0, 0x15)

    if not hasattr(window, "overlay_xy"):
        window.bind("<Map>", move, add="+")
    window.overlay_xy = x, y
    # Use the native position for monitors with negative origins.
    if x >= 0 and y >= 0:
        window.geometry(f"+{x}+{y}")
    move()


class Surface:
    def __init__(self, root, caption):
        self.root, self.caption = root, caption
        self.last = None
        self.eye = Eye()
        self.eye_frame = None
        self.scale = round(root.winfo_fpixels("1i")) / 96
        self.hwnd = ptr(user.GetParent(ptr(root.winfo_id())))
        self.width = root.winfo_reqwidth()
        self.height = root.winfo_reqheight()
        self.edge = None
        self.trim_left = 0
        self.lift = 0
        self.jump_top = None
        self.sprite_x = (self.width-W)//2
        self.dc = ptr(gdi.CreateCompatibleDC(None))
        self.bits = ptr()
        header = struct.pack("<IiiHHIIiiII", 40, self.width, -self.height, 1, 32, 0,0,0,0,0,0)
        self.dib = ptr(gdi.CreateDIBSection(self.dc, header, 0, c.byref(self.bits), None, 0))
        if not self.bits:
            gdi.DeleteDC(self.dc)
            raise c.WinError(c.get_last_error())
        c.memset(self.bits, 0, self.width * self.height * 4)
        self.old = ptr(gdi.SelectObject(self.dc, self.dib))
        self.font = ptr(gdi.CreateFontW(-round(root.winfo_fpixels("9p")),0,0,0,600,
                                       0,0,0,1,0,0,4,0,"Microsoft YaHei UI"))
        self.oldfont = ptr(gdi.SelectObject(self.dc, self.font))
        root.bind("<Destroy>", self.close, add="+")
        root.bind("<Map>", self.map, add="+")

    def map(self, event):
        if event.widget is self.root and self.last:
            pixels, _, _, theme, focus = self.last
            self.last = None
            self.paint(pixels, focus, theme, self.edge)

    def placement(self):
        """Return the native rectangle and the current monitor's usable work area."""
        rect = w.RECT()
        monitor = ptr(user.MonitorFromWindow(self.hwnd, 2))
        info = MonitorInfo(size=c.sizeof(MonitorInfo))
        if user.GetWindowRect(self.hwnd, c.byref(rect)) and user.GetMonitorInfoW(monitor, c.byref(info)):
            return rect, info.work
        return None

    def cursor_in_sprite(self):
        """Use one physical frame of reference even on a scaled, left-hand monitor."""
        point,rect = w.POINT(),w.RECT()
        with physical_coordinates():
            if not (user.GetCursorPos(c.byref(point)) and user.GetWindowRect(self.hwnd,c.byref(rect))):
                return None
        width,height = rect.right-rect.left,rect.bottom-rect.top
        if width<=0 or height<=0:
            return None
        return ((point.x-rect.left)*(self.width-self.trim_left)/width+self.trim_left-self.sprite_x,
                (point.y-rect.top)*self.height/height)

    def set_lift(self, amount):
        """Keep full headroom for the jump. Never accumulate rounding drift."""
        if self.lift == amount:
            return
        with physical_coordinates():
            placement = self.placement()
            if placement:
                rect, work = placement
                # A DPI-virtualized Tk window can land one physical pixel
                # away from the requested coordinate. Never feed that
                # rounding back into the next sample of the same jump.
                base = self.jump_top if self.jump_top is not None else rect.top
                target = min(amount, max(0, base-work.top))
                if self.move(rect.left, base-target):
                    self.jump_top = base if target else None
                    self.lift = target

    def move(self, x, y):
        # Native coordinates preserve negative monitor origins and never activate the pet.
        return bool(user.SetWindowPos(self.hwnd, None, x, y, 0, 0, 0x15))

    def fit_right_edge(self, rect, right):
        # At 150% the two nearest origins can straddle the edge by one
        # physical pixel. Try dropping one column of empty left padding.
        if self.trim_left or self.width <= W or rect.right != right+1:
            return False
        width, height = rect.right-rect.left, rect.bottom-rect.top
        if not user.SetWindowPos(self.hwnd, None, rect.left, rect.top, width-1, height, 0x14):
            return False
        self.last = None
        actual = self.placement()
        if actual and actual[0].right == right:
            self.trim_left = 1
            return True
        user.SetWindowPos(self.hwnd, None, rect.left, rect.top, width, height, 0x14)
        return False

    def close(self, event):
        if event.widget is self.root and self.dc:
            gdi.SelectObject(self.dc, self.old)
            gdi.SelectObject(self.dc, self.oldfont)
            gdi.DeleteObject(self.font)
            gdi.DeleteObject(self.dib)
            gdi.DeleteDC(self.dc)
            self.dc = None

    def badge(self, text, theme):
        """Draw a fitted, antialiased capsule into the transparent caption area."""
        size = w.SIZE()
        gdi.GetTextExtentPoint32W(self.dc,text,len(text),c.byref(size))
        h = min(self.height-H, round(27*self.scale))
        n, self.tiles = eye_strip(theme, self.scale, h)
        top = H+(self.height-H)//2-h//2
        width = min(self.width, size.cx+n+round(28*self.scale))
        left = (self.width-width)//2
        if self.edge:
            margin = min(8, left)
            left = margin if self.edge == "left" else self.width-width-margin
        radius = h/2
        light = theme == "light"
        bg = (255,255,255) if light else (40,27,25)
        rim = (232,215,212) if light else (75,56,53)
        # The GDI text is confined to the fully opaque center of the capsule.
        for y in range(h):
            row = bytearray(width*4)
            for x in range(width):
                dx = max(0,radius-min(x+.5,width-x-.5))
                dy = y+.5-radius
                edge = radius+.5-hypot(dx,dy)
                if edge <= 0:
                    continue
                alpha = min(1.,edge)
                border = min(1.,max(0.,1.55-edge))
                rgb = [round(alpha*(a*border+b*(1-border))) for a,b in zip(rim,bg)]
                row[4*x:4*x+4] = bytes((*rgb,round(alpha*255)))
            c.memmove(self.bits.value+((top+y)*self.width+left)*4,bytes(row),width*4)
        self.eye_x = left + round(9*self.scale)
        self.eye_y = top + (h-n)//2
        x = self.eye_x + n + round(6*self.scale)
        rect = w.RECT(x,top,left+width-round(9*self.scale),top+h)
        gdi.SetTextColor(self.dc,0x362322 if light else 0xFFF5F6)
        gdi.SetBkMode(self.dc,1)
        user.DrawTextW(self.dc,text,-1,c.byref(rect),0x8024)
        gdi.GdiFlush()
        n = rect.right-x
        for y in range(top+2,top+h-2):
            row = (c.c_ubyte*(n*4)).from_address(self.bits.value+(y*self.width+x)*4)
            row[3::4] = b"\xff"*n

    def paint(self, pixels, focus=False, theme="dark", edge=None):
        # The caption can make the window wider than the sprite. Keep the
        # visible grip and the physical hit coordinates on the same edge.
        if edge != "right":
            self.trim_left = 0
        if edge != self.edge:
            self.edge = edge
            self.sprite_x = {"left":-WALL_INSET, "right":self.width-W+WALL_INSET,
                             None:(self.width-W)//2}[edge]
            c.memset(self.bits, 0, self.width*self.height*4)
            self.last = None
        text, fg = self.caption["text"], self.caption["fg"]
        caption_state = (text, fg, theme, focus)
        frame = self.eye.frame
        changed = not self.last or self.last[1:] != caption_state
        if not changed and self.last[0] is pixels and (focus or frame == self.eye_frame):
            return
        style = user.GetWindowLongW(self.hwnd, -20)
        if not style & 0x80000:
            user.SetWindowLongW(self.hwnd, -20, style | 0x80000)
        stride = self.width * 4
        # Clip each row separately so the overhang cannot wrap into another row.
        source_x = max(0, -self.sprite_x)
        dest_x = max(0, self.sprite_x)
        count = min(W-source_x, self.width-dest_x)*4
        start = self.bits.value + dest_x*4
        for y in range(H):
            offset = (y*W+source_x)*4
            c.memmove(start+y*stride, pixels[offset:offset+count], count)
        if changed:
            # Zero-alpha pixels are also click-through in UpdateLayeredWindow.
            c.memset(self.bits.value + H*stride, 0, (self.height-H)*stride)
        if not focus:
            if changed:
                self.badge(text,theme)
            if changed or frame != self.eye_frame:
                # Only the small iris tile changes, never the text or hit box.
                dest = self.bits.value + self.eye_y*stride + self.eye_x*4
                start_y = max(H,self.eye_y)
                for i, row in enumerate(self.tiles[frame]):
                    if not start_y <= self.eye_y+i < self.height:
                        continue
                    c.memmove(dest+i*stride,row,len(row))
                self.eye_frame = frame
        size = w.SIZE(self.width-self.trim_left,self.height)
        blend = (c.c_ubyte*4)(0,0,255,1)
        if not user.UpdateLayeredWindow(self.hwnd, None, None, c.byref(size),
                                        self.dc, c.byref(w.POINT(self.trim_left,0)), 0, blend, 2):
            raise c.WinError(c.get_last_error())
        self.last = pixels, *caption_state
