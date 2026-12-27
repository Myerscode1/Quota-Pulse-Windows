"""Windows preview for the bundled Quota Pulse tray and local activity pet."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import subprocess
import threading
import time
import tkinter as tk
import uuid

from pulse_runtime import Snapshot, watch
from pet_visuals import draw_question, quota_tooltip_text


ASSETS = Path(__file__).with_name("assets") / "pet"
QUOTA_DIR = Path(__file__).resolve().with_name("quota")
PET_MUTEX = r"Local\QuotaPulsePetPreview"
SHOW_EVENT = PET_MUTEX + "Show"
TRAY_MUTEX = r"Local\CodexMeterTray"
TRANSPARENT = "#ff00ff"
ALERT_WIDTH = 38
ALERT_HEIGHT = 38


class PreviewInstance:
    def __init__(self):
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateEventW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)
        kernel.CreateEventW.restype = wintypes.HANDLE
        kernel.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
        kernel.CreateMutexW.restype = wintypes.HANDLE
        kernel.OpenMutexW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
        kernel.OpenMutexW.restype = wintypes.HANDLE
        kernel.SetEvent.argtypes = (wintypes.HANDLE,)
        kernel.SetEvent.restype = wintypes.BOOL
        kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel.CloseHandle.restype = wintypes.BOOL
        self.kernel = kernel
        self.event = kernel.CreateEventW(None, False, False, SHOW_EVENT)
        if not self.event:
            raise ctypes.WinError(ctypes.get_last_error())
        ctypes.set_last_error(0)
        self.mutex = kernel.CreateMutexW(None, False, PET_MUTEX)
        error = ctypes.get_last_error()
        if not self.mutex:
            kernel.CloseHandle(self.event)
            raise ctypes.WinError(error)
        self.primary = error != 183  # ERROR_ALREADY_EXISTS
        self.stop_handle = None
        self.tray_process = None
        if not self.primary:
            kernel.SetEvent(self.event)
            return
        self.stop_name = r"Local\QuotaPulseStop-" + uuid.uuid4().hex
        self.stop_handle = kernel.CreateEventW(None, True, False, self.stop_name)
        if not self.stop_handle:
            error = ctypes.get_last_error()
            self.close()
            raise ctypes.WinError(error)

    def show_requested(self):
        return self.kernel.WaitForSingleObject(self.event, 0) == 0

    def tray_running(self):
        handle = self.kernel.OpenMutexW(0x100000, False, TRAY_MUTEX)
        if handle:
            self.kernel.CloseHandle(handle)
            return True
        error = ctypes.get_last_error()
        if error != 2:  # ERROR_FILE_NOT_FOUND
            raise ctypes.WinError(error)
        return False

    def start_tray(self):
        if self.tray_running():
            raise OSError("已有 Quota Pulse 托盘正在运行，请先退出后再启动。")
        tray = QUOTA_DIR / "tray.ps1"
        if not tray.is_file():
            raise FileNotFoundError(f"缺少随附的 Quota Pulse 文件：{tray}")
        powershell = Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell/v1.0/powershell.exe"
        self.tray_process = subprocess.Popen(
            [str(powershell), "-Sta", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", str(tray), "-PetPid", str(os.getpid()), "-StopName", self.stop_name],
            cwd=QUOTA_DIR, creationflags=subprocess.CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", errors="replace",
        )

    def signal_stop(self):
        if self.stop_handle and not self.kernel.SetEvent(self.stop_handle):
            raise ctypes.WinError(ctypes.get_last_error())

    def stop_requested(self):
        return self.kernel.WaitForSingleObject(self.stop_handle, 0) == 0

    def close(self):
        self.signal_stop()
        if self.tray_process is not None:
            self.tray_process.wait()
        if self.stop_handle:
            self.kernel.CloseHandle(self.stop_handle)
        self.kernel.CloseHandle(self.mutex)
        self.kernel.CloseHandle(self.event)


def gif_delays(path):
    """Read GIF frame delays so Tk's individual frames follow the source timing."""
    data = path.read_bytes()
    if data[:6] not in (b"GIF87a", b"GIF89a"):
        raise ValueError(f"无效 GIF：{path.name}")
    packed = data[10]
    pos = 13 + (3 * (2 << (packed & 7)) if packed & 128 else 0)
    delays = []
    delay = 100

    def skip_blocks(index):
        while data[index]:
            index += data[index] + 1
        return index + 1

    while pos < len(data):
        kind = data[pos]
        pos += 1
        if kind == 0x3B:
            break
        if kind == 0x21:
            if data[pos] == 0xF9 and data[pos+1] == 4:
                delay = max(20, int.from_bytes(data[pos+3:pos+5], "little") * 10)
            pos = skip_blocks(pos+1)
        elif kind == 0x2C:
            packed = data[pos+8]
            pos += 9 + (3 * (2 << (packed & 7)) if packed & 128 else 0)
            pos = skip_blocks(pos+1)
            delays.append(delay)
            delay = 100
        else:
            raise ValueError(f"无法解析 GIF：{path.name}")
    if not delays:
        raise ValueError(f"GIF 没有图像帧：{path.name}")
    return delays


def load_animation(root, path):
    frames = []
    for index, delay in enumerate(gif_delays(path)):
        frame = tk.PhotoImage(master=root, file=str(path), format=f"gif -index {index}")
        factor = max(1, (max(frame.width(), frame.height()) + 255) // 256)
        if factor > 1:
            frame = frame.subsample(factor)
        frames.append((frame, delay))
    return frames


def read_quota_stream(stream, on_status):
    prefix = "QUOTA_STATUS "
    try:
        for line in stream:
            if line.startswith(prefix):
                try:
                    status = json.loads(line[len(prefix):])
                    on_status(status if isinstance(status, dict) else {})
                except ValueError:
                    on_status({})
    except (OSError, ValueError):
        on_status({})
    finally:
        stream.close()


class DesktopPet:
    per_pixel = False
    embedded_alert = False

    def __init__(self, root, instance):
        self.root = root
        self.instance = instance
        self.stop = threading.Event()
        self.messages = SimpleQueue()
        self.interaction_updates = SimpleQueue()
        self.interaction_signal = None
        self.interaction_pending = False
        self.interaction_details = None
        self.attention_results = SimpleQueue()
        self.attention_opening = False
        self.attention_open_after = 0
        self.attention_hint_until = 0
        self.quota_updates = SimpleQueue()
        self.quota_status = {}
        self.hover_timer = None
        self.tooltip = None
        self.dragging = False
        self.snapshot = Snapshot("unknown", 0, (), "offline")
        self.animations = self.load_animations(root)
        self.animation = "idle"
        self.frame_index = 0
        self.animation_timer = None
        self.error = None
        self.tray_ready = False
        self.tray_deadline = time.monotonic() + 10

        root.title("Quota Pulse 宠物预览")
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        if not self.per_pixel:
            root.configure(bg=TRANSPARENT)
            root.attributes("-transparentcolor", TRANSPARENT)
        width, height = self.sprite_size()
        self.canvas = tk.Canvas(root, width=width, height=height,
                                bg="#20252c" if self.per_pixel else TRANSPARENT, highlightthickness=0)
        self.canvas.pack()
        self.sprite = self.canvas.create_image(width//2, height//2)
        self.caption = tk.Label(root, fg="#ffffff", bg="#20252c", font=("Microsoft YaHei UI", 9),
                                padx=8, pady=4, width=28)
        self.caption.pack()
        self.hit_targets = (self.canvas, self.caption)
        self.alert = None
        if not self.embedded_alert:
            self.alert = tk.Toplevel(root)
            self.alert.withdraw()
            self.alert.overrideredirect(True)
            self.alert.attributes("-topmost", True)
            self.alert.configure(bg=TRANSPARENT)
            self.alert.attributes("-transparentcolor", TRANSPARENT)
            self.alert_canvas = tk.Canvas(self.alert, width=ALERT_WIDTH, height=ALERT_HEIGHT,
                                          bg=TRANSPARENT, highlightthickness=0)
            self.alert_canvas.pack()
            draw_question(self.alert_canvas)
            self.hit_targets += (self.alert_canvas,)
        self.menu = tk.Menu(root, tearoff=False)
        self.menu.add_command(label="退出 Quota Pulse", command=self.close)
        for widget in (self.canvas, self.caption):
            widget.bind("<Enter>", self.hover_enter)
            widget.bind("<Leave>", self.hover_leave)
        for widget in self.hit_targets:
            widget.bind("<ButtonPress-1>", self.begin_drag)
            widget.bind("<B1-Motion>", self.drag)
            widget.bind("<ButtonRelease-1>", self.end_drag)
            widget.bind("<Button-3>", self.show_menu)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Configure>", self.root_configured)
        root.report_callback_exception = self.callback_failed
        root.update_idletasks()
        root.geometry(f"+{max(0, root.winfo_screenwidth()-root.winfo_reqwidth()-42)}+"
                      f"{max(0, root.winfo_screenheight()-root.winfo_reqheight()-90)}")
        self.update_status(self.snapshot)
        self.animate()
        if not getattr(self, "hidden", False):
            root.deiconify()
        self.monitor_thread = threading.Thread(target=self.monitor, daemon=True)
        self.monitor_thread.start()
        self.interaction_thread = threading.Thread(target=self.monitor_interactions, daemon=True)
        self.interaction_thread.start()
        self.quota_thread = self.start_quota(instance)
        root.after(100, self.poll)

    def start_quota(self, instance):
        reader = threading.Thread(target=read_quota_stream,
                                  args=(instance.tray_process.stdout, self.quota_updates.put),
                                  daemon=True)
        reader.start()
        return reader

    def monitor(self):
        home = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")
        while not self.stop.is_set():
            try:
                watch(home / "thread_history_1.sqlite", float("inf"),
                      on_snapshot=self.messages.put, stop_event=self.stop)
                return
            except Exception:
                self.messages.put(Snapshot("unknown", 0, (), "offline"))
                if self.stop.wait(2):
                    return

    def monitor_interactions(self):
        while not self.stop.is_set():
            try:
                from interaction_source import watch_interactions
                watch_interactions(self.stop, lambda _: None, on_details=self.interaction_updates.put)
            except Exception:
                pass
            if self.stop.is_set():
                return
            self.interaction_updates.put(None)
            if self.stop.wait(2):
                return

    def update_interaction(self, details):
        self.interaction_details = details
        signal = getattr(details, "pending", None)
        signal = signal if signal is True or signal is False else None
        if self.interaction_signal is signal:
            return
        self.interaction_signal = signal
        self.attention_hint_until = 0
        was_pending = self.interaction_pending
        if signal is not None:
            self.interaction_pending = signal
        if self.alert is not None and self.interaction_pending and not was_pending:
            self.position_alert()
            self.alert.deiconify()
            self.alert.lift()
        elif self.alert is not None and was_pending and not self.interaction_pending:
            self.alert.withdraw()
        self.update_status(self.snapshot)
        if self.tooltip is not None and was_pending != self.interaction_pending:
            self.position_quota()

    def drain_interactions(self):
        try:
            while True:
                self.update_interaction(self.interaction_updates.get_nowait())
        except Empty:
            pass

    def request_attention(self):
        self.drain_interactions()
        details = self.interaction_details
        now = time.monotonic()
        if (self.stop.is_set() or self.interaction_signal is not True or details is None
                or self.attention_opening or now < self.attention_open_after):
            return
        self.attention_opening = True
        self.attention_open_after = now + 0.75
        if self.attention_hint_until:
            self.attention_hint_until = 0
            self.update_status(self.snapshot)
        try:
            threading.Thread(target=self.open_attention, args=(details,), daemon=True).start()
        except RuntimeError:
            self.attention_results.put((details, False))

    def open_attention(self, details):
        opened = None
        try:
            from interaction_source import open_attention
            if (not self.stop.is_set() and self.interaction_details == details
                    and self.interaction_signal is True and self.interaction_updates.empty()):
                opened = bool(open_attention(details))
        except Exception:
            opened = False
        finally:
            self.attention_results.put((details, opened))

    def position_alert(self, x=None, y=None):
        x = self.root.winfo_x() if x is None else x
        y = self.root.winfo_y() if y is None else y
        x += (self.root.winfo_width() - ALERT_WIDTH)//2
        y = max(0, y - ALERT_HEIGHT + 5)
        x = max(0, min(x, self.root.winfo_screenwidth()-ALERT_WIDTH))
        self.alert.geometry(f"+{x}+{y}")

    def root_configured(self, event):
        if event.widget is self.root and self.alert is not None and self.interaction_pending:
            self.position_alert()

    def update_status(self, snapshot):
        self.snapshot = snapshot
        target = "working" if snapshot.state == "working" and not self.interaction_pending else "idle"
        if target != self.animation:
            self.animation, self.frame_index = target, 0
            if self.animation_timer is not None:
                self.root.after_cancel(self.animation_timer)
                self.animate()
        labels = {"working": "运行中", "idle": "待机", "unknown": "监测失联", "interaction": "等待交互"}
        colors = {"working": "#9ceab6", "idle": "#ffffff", "unknown": "#ffd18a", "interaction": "#ffd18a"}
        status = labels.get(snapshot.state, "监测失联")
        if snapshot.state == "working":
            status += f"（{snapshot.active}）"
        color = colors.get(snapshot.state, "#ffd18a")
        if self.interaction_pending:
            status = "等你处理" if self.interaction_signal is True else "待办未确认"
            if self.attention_hint_until and self.interaction_signal is True:
                status = "暂时无法打开对话"
            color = "#ffd18a"
        elif self.interaction_signal is None:
            status += " · 待办信号不可用"
        self.caption.configure(text=status, fg=color)

    def sprite_size(self):
        return (max(frame.width() for frames in self.animations.values() for frame, _ in frames),
                max(frame.height() for frames in self.animations.values() for frame, _ in frames))

    def load_animations(self, root):
        return {name: load_animation(root, ASSETS / f"{name}.gif")
                for name in ("idle", "working")}

    def animate(self):
        frames = self.animations[self.animation]
        frame, delay = frames[self.frame_index]
        self.canvas.itemconfigure(self.sprite, image=frame)
        self.frame_index = (self.frame_index+1) % len(frames)
        self.animation_timer = self.root.after(delay, self.animate)

    def poll(self):
        if self.instance.stop_requested():
            self.close()
            return
        code = self.instance.tray_process.poll()
        if code is not None:
            if code != 0 or not self.tray_ready or self.instance.tray_running():
                self.error = f"Quota Pulse 托盘未能正常启动或已异常退出（退出码 {code}）。"
            self.close()
            return
        if not self.tray_ready:
            self.tray_ready = self.instance.tray_running()
            if not self.tray_ready and time.monotonic() >= self.tray_deadline:
                self.error = "未检测到本次 Quota Pulse 托盘启动。"
                self.close()
                return
        if self.instance.show_requested() and not getattr(self, "hidden", False):
            self.root.deiconify()
            self.root.lift()
            if self.alert is not None and self.interaction_pending:
                self.alert.lift()
        try:
            while True:
                self.update_status(self.messages.get_nowait())
        except Empty:
            pass
        self.drain_interactions()
        try:
            while True:
                details, opened = self.attention_results.get_nowait()
                self.attention_opening = False
                if (opened is False and self.interaction_signal is True
                        and self.interaction_details == details):
                    self.attention_hint_until = time.monotonic() + 2.5
                    self.update_status(self.snapshot)
        except Empty:
            pass
        if self.attention_hint_until and time.monotonic() >= self.attention_hint_until:
            self.attention_hint_until = 0
            self.update_status(self.snapshot)
        try:
            while True:
                self.quota_status = self.quota_updates.get_nowait()
        except Empty:
            pass
        if self.tooltip is not None:
            text = quota_tooltip_text(self.quota_status)
            if text != self.tooltip_text:
                self.render_quota(text)
                self.position_quota()
        self.root.after(100, self.poll)

    def hover_enter(self, event=None):
        if not self.dragging and self.hover_timer is None and self.tooltip is None:
            self.hover_timer = self.root.after(400, self.show_quota)

    def hover_leave(self, event):
        if self.root.winfo_containing(event.x_root, event.y_root) not in (self.canvas, self.caption):
            self.hide_quota()

    def show_quota(self):
        self.hover_timer = None
        if self.dragging or self.stop.is_set():
            return
        pointer = self.root.winfo_pointerxy()
        if self.root.winfo_containing(*pointer) not in (self.canvas, self.caption):
            return
        self.tooltip = tk.Toplevel(self.root)
        self.tooltip.withdraw()
        self.tooltip.overrideredirect(True)
        self.tooltip.attributes("-topmost", True)
        self.render_quota(quota_tooltip_text(self.quota_status))
        self.position_quota()
        if self.tooltip is None:
            return
        self.tooltip.deiconify()
        if self.alert is not None and self.interaction_pending:
            self.alert.lift()

    def render_quota(self, text):
        self.tooltip_text = text
        for child in self.tooltip.winfo_children():
            child.destroy()
        tk.Label(self.tooltip,text=text,justify="left",fg="#ffffff",bg="#20252c",
                 font=("Microsoft YaHei UI",10),padx=10,pady=7).pack()

    def position_quota(self):
        self.tooltip.update_idletasks()
        width, height = self.tooltip.winfo_reqwidth(), self.tooltip.winfo_reqheight()
        x = self.root.winfo_x() + (self.root.winfo_width() - width)//2
        y = self.root.winfo_y() - height - 7
        if self.alert is not None and self.interaction_pending:
            y -= ALERT_HEIGHT + 5
        if y < 0:
            y = self.root.winfo_y() + self.root.winfo_height() + 7
            if y + height > self.root.winfo_screenheight():
                x = self.root.winfo_x() - width - 7
                if x < 0:
                    x = self.root.winfo_x() + self.root.winfo_width() + 7
                y = self.root.winfo_y()
        x = max(0, min(x, self.root.winfo_screenwidth()-width))
        y = max(0, min(y, self.root.winfo_screenheight()-height))
        self.tooltip.geometry(f"+{x}+{y}")

    def hide_quota(self):
        if self.hover_timer is not None:
            self.root.after_cancel(self.hover_timer)
            self.hover_timer = None
        if self.tooltip is not None:
            tooltip = self.tooltip
            self.tooltip = None
            tooltip.destroy()

    def begin_drag(self, event):
        self.dragging = True
        self.press_position = (event.x_root, event.y_root)
        self.drag_moved = False
        self.hide_quota()
        self.drag_offset = (event.x_root-self.root.winfo_x(), event.y_root-self.root.winfo_y())

    def drag(self, event):
        if not self.dragging:
            return
        if not self.drag_moved:
            if not self.drag_threshold_crossed(event):
                return
            self.drag_moved = True
        x, y = event.x_root-self.drag_offset[0], event.y_root-self.drag_offset[1]
        x = max(0, min(x, self.root.winfo_screenwidth()-self.root.winfo_width()))
        y = max(0, min(y, self.root.winfo_screenheight()-self.root.winfo_height()))
        self.root.geometry(f"+{x}+{y}")
        if self.alert is not None and self.interaction_pending:
            self.position_alert(x, y)

    def end_drag(self, event):
        if not self.dragging:
            return
        moved = self.drag_moved or self.drag_threshold_crossed(event)
        self.dragging = False
        widget = self.root.winfo_containing(event.x_root, event.y_root)
        if not moved and widget in self.hit_targets:
            self.request_attention()
        if widget in (self.canvas, self.caption):
            self.hover_enter()

    def drag_threshold_crossed(self, event):
        dx = event.x_root-self.press_position[0]
        dy = event.y_root-self.press_position[1]
        return dx*dx + dy*dy > 25

    def show_menu(self, event):
        self.hide_quota()
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def close(self):
        self.stop.set()
        try:
            self.instance.signal_stop()
        finally:
            try:
                self.hide_quota()
            finally:
                self.root.destroy()

    def callback_failed(self, exc_type, exc, traceback):
        self.error = str(exc) or exc_type.__name__
        self.close()


def main(pet_class=DesktopPet):
    instance = None
    root = None
    pet = None
    error = None
    try:
        instance = PreviewInstance()
        if not instance.primary:
            return
        root = tk.Tk()
        root.withdraw()
        instance.start_tray()
        pet = pet_class(root, instance)
        root.mainloop()
        error = pet.error
    except Exception as exc:
        error = str(exc) or type(exc).__name__
    finally:
        if pet is not None:
            pet.stop.set()
        if instance is not None:
            instance.close()
        if root is not None:
            try:
                root.destroy()
            except tk.TclError:
                pass
        if pet is not None:
            pet.monitor_thread.join(timeout=7)
            pet.interaction_thread.join(timeout=1)
            pet.quota_thread.join(timeout=1)
    if error:
        ctypes.windll.user32.MessageBoxW(None, error, "Quota Pulse", 0x10)


if __name__ == "__main__":
    main()
