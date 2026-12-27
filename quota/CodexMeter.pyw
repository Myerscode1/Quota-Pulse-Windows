"""A local Codex quota card using only Python's standard library."""

import json
import os
import ctypes
import queue
import shutil
import subprocess
import threading
import time
from tempfile import NamedTemporaryFile
import sys
from ctypes import wintypes
from pathlib import Path
from datetime import datetime, timezone
import tkinter as tk
from tkinter import font as tkfont


BACKGROUND = "#11151C"
PANEL = "#1A2029"
MUTED = "#A7B4C6"
WHITE = "#F1F5F9"
TRACK = "#364353"
PURPLE = "#A889FA"
BLUE = "#73C9F4"

WM_APP = 0x8000
WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
NIM_ADD = 0
NIM_DELETE = 2
NIF_MESSAGE = 1
NIF_ICON = 2
NIF_TIP = 4


class NotifyIconData(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT), ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128), ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD), ("szInfo", wintypes.WCHAR * 256),
        ("uTimeoutOrVersion", wintypes.UINT), ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD), ("guidItem", ctypes.c_byte * 16),
        ("hBalloonIcon", wintypes.HICON),
    ]


def read_live_limits(*, include_unlimited=False, include_plan=False):
    return _server_read(include_unlimited=include_unlimited, include_plan=include_plan)


def read_usage():
    """Opt-in account statistics. Never slow down the regular quota poll."""
    return _server_read(usage=True)


def _server_read(*, include_unlimited=False, include_plan=False, usage=False):
    exe = shutil.which("codex.exe")
    if not exe:
        installed = (Path.home() / "AppData/Local") / "Programs/OpenAI/Codex/bin/codex.exe"
        if installed.is_file():
            exe = str(installed)
    if not exe:
        raise RuntimeError("找不到 Codex CLI")
    proc = subprocess.Popen([exe, "app-server", "--listen", "stdio://"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                            encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
    incoming = queue.Queue()

    def read_lines():
        # The reader owns the stream. Other processes may retain a write
        # handle long after app-server exits, so stop at the final RPC reply.
        try:
            with proc.stdout as stream:
                for line in stream:
                    try:
                        obj = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(obj, dict):
                        continue
                    incoming.put(obj)
                    if obj.get("id") == 2 or (obj.get("id") == 1 and "error" in obj):
                        break
        except OSError:
            pass
        finally:
            incoming.put(None)

    def cleanup():
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()

    threading.Thread(target=read_lines, daemon=True).start()

    def send(obj):
        proc.stdin.write(json.dumps(obj) + "\n")
        proc.stdin.flush()

    def response(msg_id):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            try:
                obj = incoming.get(timeout=max(.01, deadline - time.monotonic()))
            except queue.Empty:
                break
            if obj is None:
                raise RuntimeError("Codex 连接已关闭")
            if obj.get("id") == msg_id:
                if "error" in obj:
                    raise RuntimeError("额度接口暂不可用，请检查 Codex 登录和网络")
                return obj["result"]
        raise RuntimeError("读取超时，请检查 Codex 登录和网络")

    try:
        params = {"clientInfo": {"name": "dragon_quota", "version": "1.0"}}
        if usage:
            params["capabilities"] = {"experimentalApi": True}
        send({"id": 1, "method": "initialize", "params": params})
        response(1)
        send({"method": "initialized"})
        if usage:
            send({"id": 2, "method": "account/usage/read", "params": {}})
            return response(2)
        send({"id": 2, "method": "account/rateLimits/read"})
        result = response(2)
        bucket = (result.get("rateLimitsByLimitId") or {}).get("codex") or result.get("rateLimits") or {}
        windows = {}
        for key in ("primary", "secondary"):
            item = bucket.get(key) or {}
            if include_unlimited and item.get("windowDurationMins") == 10080:
                # Keep incomplete weekly windows distinct from an absent window.
                windows[10080] = item
                continue
            if item.get("windowDurationMins") in (300, 10080) and isinstance(item.get("usedPercent"), (float, int)):
                windows[item["windowDurationMins"]] = item
        summary = result.get("rateLimitResetCredits") or {}
        count = summary.get("availableCount")
        if not windows and type(count) is not int:
            raise RuntimeError("当前账户未返回这两个额度窗口")
        # The client can return a count without any expiry details.
        credits = summary.get("credits")
        expiries = [
            credit["expiresAt"] for credit in (credits if isinstance(credits, list) else [])
            if isinstance(credit, dict) and credit.get("status") == "available"
            and type(credit.get("expiresAt")) is int
            and 0 < credit["expiresAt"] < 253402214400
        ]
        limits = windows, count if type(count) is int and count >= 0 else None, expiries
        if include_plan:
            plan = bucket.get("planType") or (result.get("rateLimits") or {}).get("planType")
            return (*limits, plan)
        return limits
    finally:
        threading.Thread(target=cleanup, name="codex-rpc-cleanup", daemon=True).start()


def quota_records():
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    files = []
    for folder in ("sessions", "archived_sessions"):
        files.extend((home / folder).rglob("*.jsonl"))
    files.sort(key=lambda path: path.stat().st_mtime, reverse=True)

    for path in files[:30]:
        with path.open("rb") as stream:
            stream.seek(max(0, path.stat().st_size - 512_000))
            lines = stream.read().splitlines()
        for line in reversed(lines):
            if b'"rate_limits"' not in line:
                continue
            try:
                record = json.loads(line)
                limits = record.get("payload", {}).get("rate_limits") or {}
                if limits.get("limit_id") != "codex":
                    continue
                observed = datetime.fromisoformat(record["timestamp"].replace("Z", "+00:00"))
                yield limits, observed.astimezone()
            except (ValueError, KeyError, TypeError):
                continue


def read_limits():
    latest = next(quota_records(), None)
    if latest is None:
        raise RuntimeError("还没有找到额度记录")
    return latest


def shared_snapshot():
    return Path(os.environ["LOCALAPPDATA"]) / "CodexMeter" / "quota.json"


def save_live_snapshot(data, observed):
    path = shared_snapshot()
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump({"observed": observed.isoformat(), "limits": data}, stream)
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def current_snapshot():
    try:
        data, observed = read_limits()
    except (OSError, RuntimeError):
        data, observed = None, None
    try:
        cached = json.loads(shared_snapshot().read_text())
        timestamp = datetime.fromisoformat(cached["observed"])
        age = (datetime.now().astimezone() - timestamp).total_seconds()
        if 0 <= age < 600 and (observed is None or timestamp > observed):
            return cached["limits"], timestamp, True
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if observed is None:
        raise RuntimeError("还没有找到额度记录")
    return data, observed, False


def quota_history(start, end):
    series = {300: {}, 10080: {}}
    for limits, observed in quota_records():
        timestamp = observed.timestamp()
        if not start <= timestamp <= end:
            continue
        for window in (limits.get("primary"), limits.get("secondary")):
            if not window or window.get("window_minutes") not in series:
                continue
            try:
                reset = int(window["resets_at"])
                remaining = max(0, min(100, 100 - float(window["used_percent"])))
            except (KeyError, TypeError, ValueError):
                continue
            series[window["window_minutes"]][timestamp] = (remaining, reset)
    return {duration: sorted(points.items()) for duration, points in series.items()}


def rounded(canvas, x1, y1, x2, y2, radius, fill):
    radius = max(0, min(radius, (x2 - x1) / 2, (y2 - y1) / 2))
    if radius == 0:
        canvas.create_rectangle(x1, y1, x2, y2, fill=fill, outline="")
        return
    canvas.create_rectangle(x1 + radius, y1, x2 - radius, y2, fill=fill, outline="")
    canvas.create_rectangle(x1, y1 + radius, x2, y2 - radius, fill=fill, outline="")
    for x in (x1 + radius, x2 - radius):
        for y in (y1 + radius, y2 - radius):
            canvas.create_oval(x - radius, y - radius, x + radius, y + radius,
                               fill=fill, outline="")


class QuotaCard:
    def __init__(self):
        self.language_path = shared_snapshot().with_name("language.txt")
        try:
            self.english = self.language_path.read_text().strip() == "en"
        except OSError:
            self.english = False
        self.tray_mode = "--native-tray" in sys.argv
        self.root = tk.Tk()
        self.root.title("StellaQuota")
        self.root.withdraw()
        self.root.resizable(False, False)
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.configure(bg=BACKGROUND)
        self.expanded = False
        self.panel_width = 388
        self.quota_footers = []
        self.data = None
        self.observed = None
        self.error = None
        self.drag = None
        self.history_window = None
        self.weekly_preview = []
        self.ignore_blur_until = 0
        self.live_reply = queue.Queue()
        self.live_pending = False
        self.last_online_attempt = None
        self.live_observed = None
        self.build_panel()
        self.root.bind("<Escape>", lambda _event: self.close())
        self.root.bind("<FocusOut>", self.schedule_auto_close)
        self.root.after(30_000, self.periodic_refresh)
        if self.tray_mode:
            self.install_tray()
            self.refresh()
            self.root.withdraw()
        else:
            self.show()
        self.root.after(50, self.load_preview)

    def load_preview(self):
        now = time.time()
        try:
            self.weekly_preview = quota_history(now - 7 * 86400, now)[10080]
        except OSError:
            return
        self.draw_trend()

    def tr(self, chinese, english):
        return english if self.english else chinese

    def toggle_language(self):
        new_language = not self.english
        try:
            self.language_path.parent.mkdir(parents=True, exist_ok=True)
            self.language_path.write_text("en" if new_language else "zh", encoding="ascii")
        except OSError:
            self.error = self.tr("无法保存语言", "Unable to save language")
            self.draw()
            return
        self.english = new_language
        self.update_panel_labels()
        if self.history_window and self.history_window.winfo_exists():
            self.history_window.destroy()
        self.draw()

    def close(self):
        if self.tray_mode:
            self.hide()
        else:
            self.root.destroy()

    def install_tray(self):
        user32 = ctypes.windll.user32
        shell32 = ctypes.windll.shell32
        callback_type = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
            wintypes.WPARAM, wintypes.LPARAM)
        user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
        user32.SetWindowLongPtrW.restype = ctypes.c_void_p
        user32.CallWindowProcW.argtypes = [ctypes.c_void_p, wintypes.HWND,
                                            wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.CallWindowProcW.restype = ctypes.c_ssize_t
        user32.LoadIconW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR]
        user32.LoadIconW.restype = wintypes.HICON
        user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetAncestor.restype = wintypes.HWND
        shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD,
                                               ctypes.POINTER(NotifyIconData)]
        shell32.Shell_NotifyIconW.restype = wintypes.BOOL

        self.menu = tk.Menu(self.root, tearoff=False)
        self.menu.add_command(label="显示额度", command=self.show)
        self.menu.add_command(label="刷新", command=self.refresh)
        self.menu.add_separator()
        self.menu.add_command(label="退出 StellaQuota", command=self.quit)
        self.tray = NotifyIconData()
        self.tray.cbSize = ctypes.sizeof(NotifyIconData)
        self.tray.hWnd = user32.GetAncestor(self.root.winfo_id(), 2)
        self.tray.uID = 1
        self.tray.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        self.tray.uCallbackMessage = WM_APP + 1
        icon_id = ctypes.cast(ctypes.c_void_p(32516), wintypes.LPCWSTR)
        self.tray.hIcon = user32.LoadIconW(None, icon_id)
        self.tray.szTip = "StellaQuota · 点击查看额度"

        def window_proc(hwnd, message, wparam, lparam):
            if message == WM_APP + 1:
                if lparam == WM_LBUTTONUP:
                    self.toggle()
                elif lparam == WM_RBUTTONUP:
                    point = wintypes.POINT()
                    user32.GetCursorPos(ctypes.byref(point))
                    self.menu.tk_popup(point.x, point.y)
                return 0
            return user32.CallWindowProcW(
                self.previous_proc, hwnd, message, wparam, lparam)

        self.window_proc = callback_type(window_proc)
        self.previous_proc = user32.SetWindowLongPtrW(
            self.tray.hWnd, -4, ctypes.cast(self.window_proc, ctypes.c_void_p))
        if not self.previous_proc:
            error = ctypes.windll.kernel32.GetLastError()
            raise RuntimeError(f"无法连接窗口消息，Windows 错误 {error}")
        if not shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(self.tray)):
            error = ctypes.windll.kernel32.GetLastError()
            raise RuntimeError(f"无法创建 StellaQuota 托盘图标，Windows 错误 {error}")

    def show(self):
        self.ignore_blur_until = time.monotonic() + 0.5
        self.fit_panel(anchor=True)
        self.root.deiconify()
        self.root.lift()
        self.root.after_idle(self.root.focus_force)
        self.root.after(20, self.refresh)
        self.root.after(40, self.refresh_if_visible)

    def refresh_if_visible(self):
        if self.root.state() != "withdrawn":
            self.refresh_online()

    def schedule_auto_close(self, _event):
        if time.monotonic() >= self.ignore_blur_until:
            self.root.after(200, self.close_if_unfocused)

    def close_if_unfocused(self):
        if self.root.state() == "withdrawn":
            return
        if self.root.focus_displayof() is None:
            self.close()

    def hide(self):
        self.root.withdraw()

    def toggle(self):
        if self.root.state() == "withdrawn":
            self.show()
        else:
            self.hide()

    def quit(self):
        ctypes.windll.shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self.tray))
        ctypes.windll.user32.SetWindowLongPtrW(
            self.tray.hWnd, -4, self.previous_proc)
        self.root.destroy()

    def build_panel(self):
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)
        self.header = tk.Frame(self.root, bg=BACKGROUND, padx=10, pady=10)
        self.header.grid(row=0, column=0, sticky="ew")
        self.header.columnconfigure(0, weight=1)
        title = self.panel_label(self.header, "StellaQuota", 13, WHITE, bold=True)
        title.grid(row=0, column=0, sticky="w", padx=(4, 0))
        for widget in (self.header, title):
            widget.bind("<ButtonPress-1>", self.press)
            widget.bind("<B1-Motion>", self.move)
            widget.bind("<ButtonRelease-1>", lambda _event: setattr(self, "drag", None))
        self.expand_button = self.panel_button(self.header, "", self.toggle_layout)
        self.language_button = self.panel_button(self.header, "", self.toggle_language)
        self.refresh_button = self.panel_button(self.header, "", self.request_refresh)
        self.close_button = self.panel_button(self.header, "×", self.close)
        for column, button in enumerate((self.expand_button, self.language_button,
                                         self.refresh_button, self.close_button), 1):
            button.grid(row=0, column=column, padx=(2, 0), sticky="e")

        viewport = tk.Frame(self.root, bg=BACKGROUND)
        viewport.grid(row=1, column=0, sticky="nsew")
        viewport.columnconfigure(0, weight=1)
        viewport.columnconfigure(1, minsize=18)
        viewport.rowconfigure(0, weight=1)
        self.scroller = tk.Canvas(viewport, bg=BACKGROUND, highlightthickness=0,
                                  width=1, height=1, takefocus=False)
        self.scroller.grid(row=0, column=0, sticky="nsew")
        self.scrollbar = tk.Scrollbar(viewport, command=self.scroller.yview, takefocus=False)
        self.scrollbar.grid(row=0, column=1, sticky="ns")
        self.scroll_gutter = max(18, self.scrollbar.winfo_reqwidth())
        viewport.columnconfigure(1, minsize=self.scroll_gutter)
        self.scroller.configure(yscrollcommand=self.scrollbar.set)
        self.body = tk.Frame(self.scroller, bg=BACKGROUND)
        self.body_window = self.scroller.create_window(0, 0, anchor="nw", window=self.body)
        self.body.columnconfigure(0, weight=1)
        self.status_label = self.panel_label(self.body, "", 9, MUTED)
        self.status_label.grid(row=0, column=0, padx=14, pady=(0, 10), sticky="ew")
        self.quota_group = tk.Frame(self.body, bg=BACKGROUND)
        self.quota_group.grid(row=1, column=0, padx=10, sticky="ew")
        self.quota_cards = [self.panel_section(self.quota_group) for _ in range(2)]
        self.reset_card = self.panel_section(self.body)
        self.reset_card.grid(row=2, column=0, padx=10, pady=(2, 8), sticky="ew")
        self.trend_card = self.panel_section(self.body)
        self.trend_card.grid(row=3, column=0, padx=10, pady=(0, 10), sticky="ew")
        self.trend_label = self.panel_label(self.trend_card, "", 10, WHITE, bold=True)
        self.trend_label.grid(row=0, column=0, sticky="ew")
        self.trend_plot = tk.Canvas(self.trend_card, height=72, width=1, bg=PANEL,
                                    highlightthickness=0, takefocus=False)
        self.trend_plot.grid(row=1, column=0, sticky="ew", pady=(4, 6))
        self.history_button = self.panel_button(self.trend_card, "", self.show_history)
        self.history_button.configure(bg="#23374B", anchor="w", padx=10)
        self.history_button.grid(row=2, column=0, sticky="ew")
        self.history_button.bind("<FocusIn>", self.reveal_history_button)
        self.trend_plot.bind("<Configure>", self.draw_trend)
        self.scroller.bind("<Configure>", self.resize_body)
        self.body.bind("<Configure>", self.update_scroll_region)
        self.root.bind("<MouseWheel>", self.scroll_body, add="+")
        self.root.bind("<Prior>", lambda _event: self.scroller.yview_scroll(-1, "pages"))
        self.root.bind("<Next>", lambda _event: self.scroller.yview_scroll(1, "pages"))
        self.update_panel_labels()

    def panel_label(self, parent, text, size=10, color=WHITE, bold=False):
        return tk.Label(parent, text=text, bg=parent.cget("bg"), fg=color,
                        font=("Microsoft YaHei UI", size, "bold" if bold else "normal"),
                        anchor="w", justify="left", padx=0, pady=0)

    def panel_button(self, parent, text, command):
        button = tk.Button(parent, text=text, command=command, bg=PANEL, fg=WHITE,
                           activebackground=TRACK, activeforeground=WHITE, relief="flat",
                           font=("Microsoft YaHei UI", 9), padx=5, pady=4, takefocus=True,
                           highlightthickness=1, highlightbackground=PANEL,
                           highlightcolor=BLUE, cursor="hand2")
        button.bind("<Return>", lambda _event: button.invoke())
        return button

    def panel_section(self, parent):
        section = tk.Frame(parent, bg=PANEL, padx=12, pady=10,
                           highlightthickness=1, highlightbackground="#293442")
        section.columnconfigure(0, weight=1)
        return section

    def update_panel_labels(self):
        self.expand_button.configure(text=self.tr("收起" if self.expanded else "展开",
                                                  "Collapse" if self.expanded else "Expand"))
        self.language_button.configure(text=self.tr("EN", "中文"))
        self.refresh_button.configure(text=self.tr("刷新", "Refresh"))
        self.history_button.configure(text=self.tr("打开详细历史  ›", "Open analytics  ›"))
        self.trend_label.configure(text=self.tr("每周趋势 · 7 天", "Weekly trend · 7 days"))

    def request_refresh(self):
        self.refresh_online()

    def work_area(self):
        rect = (ctypes.c_long * 4)()
        if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
            return tuple(rect)
        return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()

    def position_panel(self, anchor=False, width=None, height=None):
        left, top, right, bottom = self.work_area()
        width = min(width or self.panel_width, right - left)
        height = min(height or self.root.winfo_height(), bottom - top)
        x = right - width - 12 if anchor else self.root.winfo_x()
        y = bottom - height - 12 if anchor else self.root.winfo_y()
        x = max(left, min(x, right - width))
        y = max(top, min(y, bottom - height))
        self.root.geometry(f"{width}x{height}{x:+d}{y:+d}")

    def two_column_minimum(self):
        normal = tkfont.Font(root=self.root, family="Microsoft YaHei UI", size=9)
        heading = tkfont.Font(root=self.root, family="Microsoft YaHei UI", size=11, weight="bold")
        title = max(heading.measure(self.tr("5 小时额度", "5-hour quota")),
                    heading.measure(self.tr("每周额度", "Weekly quota")))
        pace = max(normal.measure(self.tr("消耗偏快", "Above pace")),
                   normal.measure(self.tr("消耗偏慢", "Below pace")))
        return max(245, title + pace + 40)

    def toggle_layout(self):
        self.expanded = not self.expanded
        self.update_panel_labels()
        self.fit_panel(anchor=True)

    def fit_panel(self, anchor=False):
        left, top, right, bottom = self.work_area()
        available = max(1, right - left - 24)
        can_expand = available >= 2 * self.two_column_minimum() + 28 + self.scroll_gutter
        scale = self.root.winfo_fpixels("1i") / 96
        preferred = round((720 if self.expanded and can_expand else 388) * scale)
        self.panel_width = min(available, preferred)
        body_width = max(1, self.panel_width - self.scroll_gutter)
        self.apply_body_width(body_width)
        self.root.update_idletasks()
        height = min(self.header.winfo_reqheight() + self.body.winfo_reqheight(),
                     max(1, bottom - top - 24))
        self.position_panel(anchor=anchor, height=height)
        self.update_scroll_region()

    def resize_body(self, event):
        self.apply_body_width(event.width)
        self.update_scroll_region()

    def apply_body_width(self, width):
        self.scroller.itemconfigure(self.body_window, width=width)
        wrap = max(40, width - 24)
        self.status_label.configure(wraplength=wrap)
        available = max(1, width - 20)
        side_by_side = self.expanded and available >= 2 * self.two_column_minimum() + 8
        self.quota_group.columnconfigure(0, weight=1, uniform="quota")
        self.quota_group.columnconfigure(1, weight=int(side_by_side),
                                         uniform="quota" if side_by_side else "")
        for i, card in enumerate(self.quota_cards):
            card.grid(row=0 if side_by_side else i, column=i if side_by_side else 0,
                      sticky="nsew", padx=((0, 4) if i == 0 else (4, 0)) if side_by_side else 0,
                      pady=(0, 8))
        card_width = (available - 8) // 2 if side_by_side else available
        for footer in self.quota_footers:
            footer.configure(wraplength=max(40, card_width - 20))

    def update_scroll_region(self, _event=None):
        self.scroller.configure(scrollregion=self.scroller.bbox("all"))
        if self.body.winfo_reqheight() > self.scroller.winfo_height():
            self.scrollbar.grid()
        else:
            self.scroller.yview_moveto(0)
            self.scrollbar.grid_remove()

    def scroll_body(self, event):
        if event.widget.winfo_toplevel() is self.root:
            self.scroller.yview_scroll(-max(1, abs(event.delta) // 120) *
                                       (1 if event.delta > 0 else -1), "units")
            return "break"

    def reveal_history_button(self, _event):
        if self.body.winfo_reqheight() > self.scroller.winfo_height():
            self.scroller.yview_moveto(1)


    def press(self, event):
        self.drag = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def move(self, event):
        if self.drag:
            left, top, right, bottom = self.work_area()
            x = max(left, min(event.x_root - self.drag[0], right - self.root.winfo_width()))
            y = max(top, min(event.y_root - self.drag[1], bottom - self.header.winfo_height()))
            self.root.geometry(f"{x:+d}{y:+d}")

    def periodic_refresh(self):
        self.refresh()
        if self.last_online_attempt is None or time.monotonic() - self.last_online_attempt >= 45:
            self.refresh_if_visible()
        self.root.after(30_000, self.periodic_refresh)

    def show_history(self):
        if self.history_window and self.history_window.winfo_exists():
            self.history_window.lift()
            return
        window = self.history_window = tk.Toplevel(self.root)
        window.title("StellaQuota")
        window.configure(bg=BACKGROUND)
        window.resizable(False, False)
        window.overrideredirect(True)
        window.bind("<Escape>", lambda _event: window.destroy())
        titlebar = tk.Frame(window, bg=PANEL)
        titlebar.pack(fill="x")
        title = tk.Label(titlebar, text="StellaQuota", bg=PANEL, fg=WHITE,
                         font=("Microsoft YaHei UI", 11, "bold"))
        title.pack(side="left", padx=16, pady=9)
        tk.Button(titlebar, text="×", command=window.destroy, bg=PANEL,
                  fg=WHITE, activebackground=TRACK, activeforeground=WHITE,
                  relief="flat", cursor="hand2", width=4).pack(side="right", padx=6)
        drag_origin = None

        def start_drag(event):
            nonlocal drag_origin
            drag_origin = (event.x_root - window.winfo_x(), event.y_root - window.winfo_y())

        def drag_window(event):
            if drag_origin:
                window.geometry(f"{event.x_root - drag_origin[0]:+d}{event.y_root - drag_origin[1]:+d}")

        for surface in (titlebar, title):
            surface.bind("<ButtonPress-1>", start_drag)
            surface.bind("<B1-Motion>", drag_window)
        tk.Label(window, text=self.tr("额度分析", "Usage analytics"), bg=BACKGROUND,
                 fg=WHITE, font=("Microsoft YaHei UI", 21, "bold")).pack(anchor="w", padx=20, pady=(18, 2))
        tk.Label(window, text=self.tr("额度走势与重置周期", "Quota history and reset cycles"),
                 bg=BACKGROUND, fg=MUTED).pack(anchor="w", padx=20)
        controls = tk.Frame(window, bg=BACKGROUND)
        controls.pack(fill="x", padx=20, pady=(12, 0))
        duration_choice = tk.StringVar(window, self.tr("每周额度", "Weekly quota"))
        period = 7
        selector = tk.OptionMenu(controls, duration_choice, self.tr("每周额度", "Weekly quota"), self.tr("5 小时额度", "5-hour quota"),
                                 command=lambda _selection: plot(period))
        selector.configure(bg=PANEL, fg=WHITE, activebackground=TRACK, activeforeground=WHITE)
        selector.pack(side="right")
        summary = tk.Frame(window, bg=PANEL)
        summary.pack(fill="x", padx=20, pady=12)
        labels = {"剩余额度": self.tr("剩余额度", "Remaining"),
                  "距重置": self.tr("距重置", "Resets in"),
                  "本周期已用": self.tr("本周期已用", "Used this cycle")}
        metrics = []
        for label in ("剩余额度", "距重置", "本周期已用"):
            group = tk.Frame(summary, bg=PANEL)
            group.pack(side="left", expand=True, fill="x", padx=12, pady=8)
            tk.Label(group, text=labels.get(label, label), bg=PANEL, fg=MUTED).pack(anchor="w")
            value = tk.Label(group, text="—", bg=PANEL, fg=WHITE,
                             font=("Microsoft YaHei UI", 16, "bold"))
            value.pack(anchor="w")
            metrics.append(value)
        chart = tk.Canvas(window, width=566, height=266, bg=BACKGROUND,
                          highlightthickness=0)
        chart.pack()
        status = tk.Label(window, bg=BACKGROUND, fg=MUTED)
        status.pack(anchor="w", padx=20, pady=(0, 12))
        plotted_points = []
        default_status = ""

        def clear_cursor(_event=None):
            chart.delete("cursor")
            status.config(text=default_status)

        def show_sample(event):
            clear_cursor()
            if not plotted_points or not (54 <= event.x <= 542 and 24 <= event.y <= 224):
                return
            x, y, stamp, remaining, duration, color = min(
                plotted_points,
                key=lambda point: (point[0] - event.x) ** 2 + (point[1] - event.y) ** 2)
            if (x - event.x) ** 2 + (y - event.y) ** 2 > 14 ** 2:
                return
            chart.create_line(x, 24, x, 224, fill=MUTED, dash=(2, 3), tags="cursor")
            chart.create_oval(x - 4, y - 4, x + 4, y + 4, fill=color,
                              outline=WHITE, tags="cursor")
            when = datetime.fromtimestamp(stamp).strftime("%m-%d %H:%M")
            label = "5 小时" if duration == 300 else "每周"
            status.config(text=f"{when} · {label}剩余 {remaining:g}%")

        chart.bind("<Motion>", show_sample)
        chart.bind("<Leave>", clear_cursor)

        def plot(days):
            nonlocal default_status, period
            period = days
            chart.delete("all")
            plotted_points.clear()
            end = datetime.now().timestamp()
            start = end - days * 86400
            duration = 10080 if duration_choice.get() == self.tr("每周额度", "Weekly quota") else 300
            active = next((item for item in ((self.data or {}).get("primary"),
                                             (self.data or {}).get("secondary"))
                           if item and item.get("window_minutes") == duration), None)
            values = ("—", "—", "—")
            if active and (not active.get("resets_at") or active["resets_at"] > end):
                used = max(0, min(100, float(active["used_percent"])))
                reset = active.get("resets_at")
                if reset:
                    hours, minutes = divmod(int((reset - end + 59) // 60), 60)
                    remaining_time = self.tr(f"{hours}小时 {minutes}分", f"{hours}h {minutes}m")
                else:
                    remaining_time = "未知"
                values = (f"{100 - used:g}%", remaining_time, f"{used:g}%")
            for widget, value in zip(metrics, values):
                widget.config(text=value)
            try:
                series = quota_history(start, end)
            except OSError:
                default_status = "无法读取本地额度记录"
                clear_cursor()
                return
            for percent in (0, 25, 50, 75, 100):
                y = 224 - percent * 2
                chart.create_line(54, y, 542, y, fill=TRACK)
                chart.create_text(44, y, text=f"{percent}%", fill=MUTED, anchor="e")
            for step in range(5):
                stamp = start + (end - start) * step / 4
                label = datetime.fromtimestamp(stamp).strftime("%H:%M" if days == 1 else "%m-%d")
                chart.create_text(54 + 122 * step, 246, text=label, fill=MUTED)
            for duration, color in ((duration, BLUE if duration == 10080 else PURPLE),):
                if series[duration]:
                    reset = series[duration][-1][1][1]
                    cycle_start = reset - duration * 60
                    reference_start = max(start, cycle_start)
                    reference_end = min(end, reset)
                    if reference_start < reference_end:
                        chart.create_line(
                            54 + 488 * (reference_start - start) / (end - start),
                            224 - 200 * (reset - reference_start) / (duration * 60),
                            54 + 488 * (reference_end - start) / (end - start),
                            224 - 200 * (reset - reference_end) / (duration * 60),
                            fill=color, dash=(5, 4))
                previous = None
                for stamp, (remaining, reset) in series[duration]:
                    x = 54 + 488 * (stamp - start) / (end - start)
                    y = 224 - remaining * 2
                    plotted_points.append((x, y, stamp, remaining, duration, color))
                    if previous:
                        prev_stamp, prev_reset, prev_x, prev_y = previous
                        if prev_reset and prev_stamp < prev_reset <= stamp:
                            marker = 54 + 488 * (prev_reset - start) / (end - start)
                            chart.create_line(marker, 24, marker, 224, fill=color, dash=(2, 4))
                        elif stamp - prev_stamp <= 3600:
                            chart.create_rectangle(prev_x, prev_y, x, 224,
                                                   fill="#123344", outline="")
                            chart.create_line(prev_x, prev_y, x, prev_y, x, y, fill=color, width=2)
                    chart.create_oval(x - 2, y - 2, x + 2, y + 2, fill=color, outline="")
                    previous = stamp, reset, x, y
            default_status = (self.tr("斜虚线为匀速参考 · 竖虚线为重置 · 缺记录处留空", "Dashed slope: steady pace · Vertical dashes: resets")
                              if plotted_points else self.tr("这段时间暂无本地额度记录", "No local samples in this range"))
            clear_cursor()

        for days, label in ((1, self.tr("24 小时", "24 hours")), (7, self.tr("7 天", "7 days"))):
            tk.Button(controls, text=label, command=lambda period=days: plot(period),
                      bg=PANEL, fg=WHITE, relief="flat").pack(side="left", padx=(0, 8))
        plot(period)
        window.update_idletasks()
        x = max(0, self.root.winfo_x() + self.root.winfo_width() - window.winfo_reqwidth())
        y = max(0, self.root.winfo_y() + self.root.winfo_height() - window.winfo_reqheight())
        window.geometry(f"+{x}+{y}")
        window.lift()
        window.focus_force()

    def refresh(self):
        try:
            data, observed, live = current_snapshot()
            if not self.observed or observed >= self.observed:
                self.data, self.observed = data, observed
                self.live_observed = observed if live else None
            self.error = None
        except (OSError, RuntimeError, ValueError, KeyError) as error:
            self.error = str(error)
        self.draw()

    def refresh_online(self):
        if self.live_pending:
            return
        self.live_pending = True
        self.last_online_attempt = time.monotonic()
        self.draw()

        def query():
            try:
                windows, reset_count, expiries = read_live_limits()
                data = {"reset_count": reset_count, "reset_expiries": expiries}
                for field, (duration, item) in zip(("primary", "secondary"), windows.items()):
                    data[field] = {"window_minutes": duration,
                                   "used_percent": item["usedPercent"],
                                   "resets_at": item.get("resetsAt")}
                self.live_reply.put((data, None))
            except Exception:
                self.live_reply.put((None, self.tr("实时查询失败", "Live refresh failed")))

        threading.Thread(target=query, daemon=True).start()
        self.root.after(100, self.finish_online_refresh)

    def finish_online_refresh(self):
        try:
            data, error = self.live_reply.get_nowait()
        except queue.Empty:
            self.root.after(100, self.finish_online_refresh)
            return
        self.live_pending = False
        if data:
            self.data = data
            self.observed = self.live_observed = datetime.now().astimezone()
            try:
                save_live_snapshot(data, self.observed)
            except OSError:
                error = "实时额度已读取，托盘同步失败"
        else:
            self.refresh()
        self.error = error
        self.draw()

    def quota_bar(self, parent, row, label, percent, color, emphasis=False):
        self.panel_label(parent, label, 9, MUTED).grid(row=row, column=0, sticky="sw")
        value = "—" if percent is None else f"{percent:.0f}%"
        self.panel_label(parent, value, 21 if emphasis else 10,
                         color if emphasis else WHITE, bold=True).grid(
            row=row, column=1, sticky="e", padx=(8, 0))
        bar = tk.Canvas(parent, height=10, width=1, bg=PANEL, highlightthickness=0,
                        takefocus=False)
        bar.grid(row=row+1, column=0, columnspan=2, sticky="ew", pady=(3, 6))

        def paint(event):
            bar.delete("all")
            right = max(4, event.width-4)
            bar.create_line(4, 5, right, 5, fill=TRACK, width=6, capstyle=tk.ROUND)
            if percent:
                bar.create_line(4, 5, 4+(right-4)*percent/100, 5,
                                fill=color, width=6, capstyle=tk.ROUND)

        bar.bind("<Configure>", paint)

    def draw_quota(self, parent, title, window, color):
        self.panel_label(parent, title, 11, WHITE, bold=True).grid(row=0, column=0, sticky="w")
        if not window:
            self.panel_label(parent, self.tr("暂无数据", "No data"), 10, MUTED).grid(
                row=1, column=0, sticky="w", pady=(7, 0))
            return
        reset = window.get("resets_at")
        remaining = max(0, min(100, 100 - float(window["used_percent"])))
        seconds = reset - time.time() if reset else None
        if seconds is not None and seconds <= 0:
            self.panel_label(parent, self.tr("等待新记录", "Waiting for data"), 10, MUTED).grid(
                row=1, column=0, sticky="w", pady=(7, 0))
            return
        time_percent = min(100, seconds / (window["window_minutes"] * 60) * 100) if seconds is not None else None
        if time_percent is not None:
            gap = remaining - time_percent
            if gap <= -5:
                pace, tone = self.tr("消耗偏快", "Above pace"), "#F59E0B"
            elif gap >= 5:
                pace, tone = self.tr("消耗偏慢", "Below pace"), "#2DD4BF"
            else:
                pace, tone = self.tr("节奏正常", "On pace"), MUTED
            self.panel_label(parent, pace, 9, tone).grid(row=0, column=1, sticky="e", padx=(8, 0))
        self.quota_bar(parent, 1, self.tr("剩余额度", "Quota remaining"), remaining, color, True)
        self.quota_bar(parent, 3, self.tr("剩余时间", "Time remaining"), time_percent, "#2DD4BF")
        if reset:
            deadline = datetime.fromtimestamp(reset).strftime("%m-%d %H:%M")
            hours, minutes = divmod(int((seconds + 59) // 60), 60)
            countdown = self.tr(f"{hours}小时{minutes}分", f"{hours}h {minutes}m")
            detail = self.tr(f"{countdown}后重置 · {deadline}", f"Resets in {countdown} · {deadline}")
        else:
            detail = self.tr("重置时间未知", "Reset time unknown")
        footer = self.panel_label(parent, detail, 9, MUTED)
        footer.grid(row=5, column=0, columnspan=2, sticky="ew")
        self.quota_footers.append(footer)

    def draw_resets(self, data):
        card = self.reset_card
        self.panel_label(card, self.tr("额度重置机会", "Reset opportunities"), 10, WHITE, True).grid(
            row=0, column=0, sticky="w")
        count = data.get("reset_count")
        if self.live_pending:
            status = self.tr("查询中…", "Refreshing…")
        elif count is None:
            status = self.tr("次数未知", "Count unknown")
        else:
            status = self.tr(f"可用 {count} 次", f"{count} available")
        self.panel_label(card, status, 9, MUTED).grid(row=0, column=1, sticky="e", padx=(8, 0))
        if not count or self.live_pending:
            return
        now = time.time()
        dates = sorted(stamp for stamp in (data.get("reset_expiries") or []) if stamp > now)
        if not dates:
            self.panel_label(card, self.tr("暂无到期时间", "Expiry unavailable"), 9, MUTED).grid(
                row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))
        for row, expiry in enumerate(dates, 1):
            days, minutes = divmod(int((expiry - now + 59) // 60), 1440)
            hours, minutes = divmod(minutes, 60)
            left = self.tr(f"{days}天 {hours}小时", f"{days}d {hours}h") if days else self.tr(
                f"{hours}小时 {minutes}分", f"{hours}h {minutes}m")
            accent = "#F59E0B" if expiry - now <= 86400 else BLUE
            self.panel_label(card, self.tr(f"{left}后到期", f"Expires in {left}"), 9, accent).grid(
                row=row, column=0, sticky="w", pady=(6, 0))
            deadline = datetime.fromtimestamp(expiry).strftime("%m-%d %H:%M")
            self.panel_label(card, deadline, 9, MUTED).grid(row=row, column=1, sticky="e", pady=(6, 0))

    def draw_trend(self, _event=None):
        chart = self.trend_plot
        chart.delete("all")
        width = chart.winfo_width()
        if width < 12:
            return
        end = time.time()
        start = end - 7 * 86400
        left, right, baseline = 4, width - 4, 64
        chart.create_line(left, baseline, right, baseline, fill=TRACK)
        chart.create_line(left, 35, right, 35, fill=TRACK, dash=(2, 4))
        previous = None
        for stamp, (remaining, reset) in self.weekly_preview:
            if not start <= stamp <= end:
                continue
            x = left + (right - left) * (stamp - start) / (end - start)
            y = baseline - 54 * remaining / 100
            if previous:
                old_stamp, old_reset, old_x, old_y = previous
                if stamp - old_stamp <= 3600 and not old_stamp < old_reset <= stamp:
                    area = chart.create_rectangle(old_x, old_y, x, baseline,
                                                  fill="#17373D", outline="")
                    chart.tag_lower(area)
                    chart.create_line(old_x, old_y, x, old_y, x, y, fill="#2DD4BF", width=2)
            chart.create_oval(x-1, y-1, x+1, y+1, fill="#2DD4BF", outline="")
            previous = stamp, reset, x, y
        if previous is None:
            chart.create_text(left, 20, text=self.tr("暂无记录", "No history"), fill=MUTED, anchor="w")
        else:
            stamp, reset, x, y = previous
            chart.create_oval(x - 3, y - 3, x + 3, y + 3, fill="#2DD4BF", outline="")

    def draw(self):
        data = self.data or {}
        windows = {item.get("window_minutes"): item for item in
                   (data.get("primary"), data.get("secondary")) if item}
        if self.observed:
            age = (datetime.now().astimezone() - self.observed).total_seconds()
            if age > 600:
                prefix = self.tr("旧记录 · ", "Stale · ")
            elif self.live_observed:
                prefix = self.tr("实时查询 ", "Live · ")
            else:
                prefix = self.tr("本地记录 ", "Local · ")
            status = prefix + self.observed.strftime("%m-%d %H:%M")
        else:
            status = self.tr("等待数据", "Waiting for data")
        if self.error:
            status = self.error + "\n" + status
        self.status_label.configure(text=status)
        self.quota_footers.clear()
        for card in (*self.quota_cards, self.reset_card):
            for widget in card.winfo_children():
                widget.destroy()
        self.draw_quota(self.quota_cards[0], self.tr("5 小时额度", "5-hour quota"),
                        windows.get(300), BLUE)
        self.draw_quota(self.quota_cards[1], self.tr("每周额度", "Weekly quota"),
                        windows.get(10080), PURPLE)
        self.draw_resets(data)
        self.draw_trend()
        self.fit_panel()


if __name__ == "__main__":
    if "--status" in sys.argv:
        limits, observed, _ = current_snapshot()
        result = {"observed": observed.isoformat()}
        windows = {item.get("window_minutes"): item for item in
                   (limits.get("primary"), limits.get("secondary")) if item}
        for duration, label in ((300, "five_hour"), (10080, "weekly")):
            window = windows.get(duration)
            unlimited = window.get("unlimited") if window else limits.get("weekly_unlimited")
            if duration == 10080 and unlimited is True:
                result.update(weekly=None, weekly_reset=None, weekly_unlimited=True)
                continue
            reset = window.get("resets_at") if window else None
            active = window and type(window.get("used_percent")) in (int, float) and (not reset or reset > datetime.now().timestamp())
            result[label] = max(0, min(100, 100 - float(window["used_percent"]))) if active else None
            result[label + "_reset"] = reset if active else None
        if "--record" in sys.argv:
            sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
            from type_b import samples, prefs
            if not result.get("weekly_unlimited") and 10080 not in windows and result["five_hour"] is not None:
                result["weekly_unlimited"] = prefs.read()["unlimited_if_missing"]
            samples.record(result)
        print(json.dumps(result))
    else:
        card = QuotaCard()
        card.root.mainloop()


