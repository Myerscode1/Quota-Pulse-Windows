"""Custom caption for the resizable Windows hub."""
import ctypes
from ctypes import wintypes
import tkinter as tk
from type_b.quick import identity_mark


user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetParent.argtypes = (wintypes.HWND,)
user32.GetParent.restype = wintypes.HWND
user32.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
user32.SetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.LONG)
user32.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                               ctypes.c_int, ctypes.c_int, wintypes.UINT)
user32.IsZoomed.argtypes = (wintypes.HWND,)
user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

GWL_STYLE = -16
WS_CAPTION = 0x00C00000
WM_SYSCOMMAND = 0x0112
SC_MINIMIZE = 0xF020
SC_MAXIMIZE = 0xF030
SC_RESTORE = 0xF120

# A captionless resizing frame otherwise maximizes over the Windows taskbar.
class MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT),
                ("work", wintypes.RECT), ("flags", wintypes.DWORD)]


shell = ctypes.WinDLL("comctl32")
window_proc = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
                               wintypes.WPARAM, wintypes.LPARAM, ctypes.c_size_t, ctypes.c_size_t)
shell.DefSubclassProc.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
shell.DefSubclassProc.restype = ctypes.c_ssize_t
shell.SetWindowSubclass.argtypes = (wintypes.HWND, window_proc, ctypes.c_size_t, ctypes.c_size_t)
shell.RemoveWindowSubclass.argtypes = (wintypes.HWND, window_proc, ctypes.c_size_t)
user32.MonitorFromWindow.argtypes = (wintypes.HWND, wintypes.DWORD)
user32.MonitorFromWindow.restype = wintypes.HANDLE
user32.GetMonitorInfoW.argtypes = (wintypes.HANDLE, ctypes.POINTER(MonitorInfo))


@window_proc
def work_bounds(handle, msg, wp, lp, ident, dpi):
    if msg == 0x82:  # WM_NCDESTROY
        shell.RemoveWindowSubclass(handle, work_bounds, ident)
    result = shell.DefSubclassProc(handle, msg, wp, lp)
    if msg == 0x24 and lp:  # WM_GETMINMAXINFO
        info = MonitorInfo(ctypes.sizeof(MonitorInfo))
        if user32.GetMonitorInfoW(user32.MonitorFromWindow(handle, 2), ctypes.byref(info)):
            box = info.work
            width, height = box.right-box.left, box.bottom-box.top
            points = (wintypes.POINT * 5).from_address(lp)
            edge = wintypes.RECT()
            user32.AdjustWindowRectEx(ctypes.byref(edge), 0x40000, False, 0)
            points[1] = wintypes.POINT(width+edge.right-edge.left, height+edge.bottom-edge.top)
            points[2] = wintypes.POINT(box.left-info.monitor.left+edge.left, box.top-info.monitor.top+edge.top)
            points[3] = wintypes.POINT(min(width, 840*dpi//96), min(height, 470*dpi//96))
    return result


def hwnd(root):
    return user32.GetParent(root.winfo_id())


def buffer_children(root, enabled=True):
    """Composite Tk child HWNDs together, including native button backgrounds."""
    handle = root.winfo_id()
    ex_style = user32.GetWindowLongW(handle, -20)
    flag = 0x02000000  # WS_EX_COMPOSITED
    user32.SetWindowLongW(handle, -20, ex_style | flag if enabled else ex_style & ~flag)


class Scrollbar(tk.Canvas):
    """A theme-aware thumb with a larger hit target than its visible width."""
    def __init__(self, parent, panel):
        super().__init__(parent, width=panel.s(14), bg=panel.bg, highlightthickness=0, bd=0)
        self.normal, self.hot = panel.subtle, panel.lav
        self.minimum = panel.s(32)
        self.first, self.last = 0., 1.
        self.grip = None
        self.thumb = self.create_line(0,0,0,0, width=panel.s(6), fill=self.normal, capstyle="round")
        self.bind("<Configure>", self.draw)
        self.bind("<Enter>", lambda _: self.itemconfigure(self.thumb, fill=self.hot))
        self.bind("<Leave>", lambda _: self.itemconfigure(self.thumb, fill=self.normal))
        self.bind("<ButtonPress-1>", self.press)
        self.bind("<B1-Motion>", self.drag)

    def set(self, first, last):
        self.first, self.last = float(first), float(last)
        self.draw()

    def draw(self, event=None):
        height = self.winfo_height()
        visible = self.last-self.first
        length = min(height, max(self.minimum, height*visible))
        self.travel = (height-length)/max(1e-8, 1-visible)
        self.top = self.first*self.travel
        self.bottom = self.top+length
        x = self.winfo_width()/2
        inset = min(x, length/2)
        self.coords(self.thumb, x, self.top+inset, x, self.bottom-inset)

    def press(self, event):
        self.grip = None
        if self.top <= event.y <= self.bottom:
            self.grip = event.y-self.top
        else:
            self.command("scroll", -1 if event.y < self.top else 1, "pages")

    def drag(self, event):
        if self.grip is not None and self.travel:
            self.command("moveto", (event.y-self.grip)/self.travel)


class PanelWindow:
    """Keep the native wrapper alive when switching between popup and hub."""
    def __init__(self, root):
        self.root = root
        root.update_idletasks()
        self.handle = hwnd(root)
        self.style = user32.GetWindowLongW(self.handle, GWL_STYLE)
        self.extended = user32.GetWindowLongW(self.handle, -20)

    def mode(self, compact):
        # Tk's overrideredirect recreates the wrapper on Windows. Change only
        # the hidden wrapper's frame, leaving Tk's client and buffer intact.
        h = self.handle
        # Root compositing leaves unpainted bands along padded Tk frames.
        # The wrapper is cloaked until the client has painted its first frame.
        buffer_children(self.root, False)
        if compact:
            shell.RemoveWindowSubclass(h, work_bounds, 1)
        popup = (self.style & 0x0000FFFF) | 0x86000000  # POPUP, CLIPCHILDREN, CLIPSIBLINGS
        user32.SetWindowLongW(h, GWL_STYLE, popup if compact else self.style)
        user32.SetWindowLongW(h, -20, 0x80 if compact else self.extended)  # TOOLWINDOW
        user32.SetWindowPos(h, None, 0, 0, 0, 0, 0x37)
        self.root.attributes("-topmost", compact)

    def position(self, x, y, width, height):
        # Tk still budgets for a caption. The popup uses exact physical pixels.
        user32.SetWindowPos(self.handle, None, x, y, width, height, 0x14)

    def bounds(self):
        # Tk's geometry can lag while the wrapper is cloaked or being dragged.
        rect = wintypes.RECT()
        if user32.GetWindowRect(wintypes.HWND(self.handle),ctypes.byref(rect)):
            return rect
        return None

    def show(self, compact):
        if not compact:
            sync(self.root)
        # Keep the first layout and native button painting off screen.
        cloak = wintypes.BOOL(True)
        set_attr = ctypes.windll.dwmapi.DwmSetWindowAttribute
        hidden = set_attr(wintypes.HWND(self.handle), 13, ctypes.byref(cloak), ctypes.sizeof(cloak)) == 0
        try:
            self.root.deiconify()
            self.root.update_idletasks()
            user32.RedrawWindow(wintypes.HWND(self.handle), None, None, 0x181)
            self.root.update_idletasks()
        finally:
            if hidden:
                cloak.value = False
                set_attr(wintypes.HWND(self.handle), 13, ctypes.byref(cloak), ctypes.sizeof(cloak))


def sync(root):
    """Remove the native caption while preserving the shell-managed sizing frame."""
    handle = hwnd(root)
    style = user32.GetWindowLongW(handle, GWL_STYLE)
    if style & WS_CAPTION:
        shell.SetWindowSubclass(handle, work_bounds, 1, round(root.winfo_fpixels("1i")))
        user32.SetWindowLongW(handle, GWL_STYLE, style & ~WS_CAPTION)
        # Recalculate the frame without moving, resizing, activating or reordering.
        user32.SetWindowPos(handle, None, 0, 0, 0, 0, 0x37)


def caption(panel):
    root = panel.root
    bar = tk.Frame(root, bg=panel.surface)
    bar.pack(side="top", fill="x")
    brand = identity_mark(bar, panel)
    brand.pack(side="left", padx=(panel.s(14),panel.s(5)))
    title = tk.Label(bar, text="Quota Pulse", anchor="w",
                     bg=panel.surface, fg=panel.text, font=("Segoe UI", 10, "bold"))
    title.pack(side="left", fill="both", expand=True)

    def command(code):
        user32.PostMessageW(hwnd(root), WM_SYSCOMMAND, code, 0)

    def maximize(event=None):
        command(SC_RESTORE if user32.IsZoomed(hwnd(root)) else SC_MAXIMIZE)

    # Start the system move loop only once a drag begins. A double-click can
    # then reach Tk without the first click entering a modal Win32 move loop.
    def move(event):
        user32.ReleaseCapture()
        pos = (event.x_root & 0xffff) | ((event.y_root & 0xffff) << 16)
        user32.PostMessageW(hwnd(root), 0xA1, 2, pos)  # WM_NCLBUTTONDOWN, HTCAPTION

    for widget in (title, bar, brand):
        widget.bind("<B1-Motion>", move)
        widget.bind("<Double-Button-1>", maximize)

    def button(symbol, action, hover):
        control = tk.Button(bar, text=symbol, command=action, width=4,
                            relief="flat", bd=0, highlightthickness=0,
                            bg=panel.surface, fg=panel.text, activebackground=hover,
                            activeforeground=panel.text, font=("Segoe MDL2 Assets", 10))
        control.pack(side="right", fill="y", ipady=panel.s(5), ipadx=panel.s(8))
        control.bind("<Enter>", lambda event: control.configure(bg=hover))
        control.bind("<Leave>", lambda event: control.configure(bg=panel.surface))
        return control

    button("\uE8BB", root.destroy, panel.rose)
    zoom = button("\uE922", maximize, panel.border)
    button("\uE921", lambda: command(SC_MINIMIZE), panel.border)

    def update_glyph(event):
        if event.widget is root:
            zoom.configure(text="\uE923" if user32.IsZoomed(hwnd(root)) else "\uE922")

    # The caption is rebuilt on redraw, so remove its root handler with it.
    binding = root.bind("<Configure>", update_glyph, add="+")
    zoom.bind("<Destroy>", lambda event: root.unbind("<Configure>", binding))
    zoom.configure(text="\uE923" if user32.IsZoomed(hwnd(root)) else "\uE922")
    return bar
