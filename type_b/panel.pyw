"""Quota Pulse · Type B, launched on demand by the Windows tray."""
import ctypes
from ctypes import wintypes
import mmap
import json
import os
from pathlib import Path
from queue import Empty, Queue
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(1, str(HERE.parent))

import analytics
import chrome
import hub
import companion
import prefs
from type_b import pearl, account, data, monitors, quick, quota_service, reveal, samples, tasks, usage_view, workspace_view
from type_b.workspace import Tabs
from type_b import context_usage
from pulse_runtime import thread_url


TABS = {
    "overview": ("总览", "Overview"), "tasks": ("任务中心", "Tasks"),
    "analytics": ("用量分析", "Analytics"), "companion": ("桌面伙伴", "Companion"),
    "settings": ("设置", "Settings"),
}
QUICK_COLORS = pearl.COLORS
PALETTES = {theme: tuple(c[k] for k in ("bg-desktop","bg-panel","text-primary",
    "text-secondary","accent-wk","accent-5h","accent-gold","accent-rose",
    "border-strong","bg-elevated","text-muted")) for theme,c in QUICK_COLORS.items()}


def popup_geometry(scale, work_width, work_height, screen_height):
    """Size once in device pixels. The work area already excludes the taskbar."""
    def px(n):
        return round(n*scale)
    margin = px(12)
    stacked = work_width < px(820) or screen_height < px(660) or work_height < px(612)
    width = min(px(404 if stacked else 760), work_width-2*margin)
    height = min(px(588), work_height-2*margin, screen_height-px(70))
    return max(1,width), max(1,height), max(0,width-px(404))


class Panel:
    def __init__(self, root):
        self.root = root
        root.withdraw()
        root.title("Quota Pulse")
        self.screen = monitors.at(*root.winfo_pointerxy())
        # Tk's millimetre conversion may report 143.8 for a 144 DPI display.
        self.scale = round(root.winfo_fpixels("1i")) / 96
        self.prefs = prefs.read()
        self.expanded = self.busy = self.connected = False
        self.monitor = "checking"
        self.task_checked = None
        self.data = data._quota({}, None, "none", False)
        self.scope = None
        self.ticket = None
        self.tasks = []
        self.contexts = {}
        self.context_reader = context_usage.Reader()
        self.approval = mmap.mmap(-1, 1, tagname=r"Local\QuotaPulseApproval")
        self.approval_pending = bool(self.approval[0])
        self.history = {300: [], 10080: []}
        self.page = "quick"
        self.usage = self.drawer_view = None
        self.native_workspace = False
        self.native_quick = False
        self.history_mode = False
        self.history_cycle = None
        self.pending = set()
        self.replies = Queue()
        self.offset = None
        self.placed = False
        self.canvas = None
        self.reveal = reveal.Reveal(root)
        self.readings = []
        self.view_key = None
        self.quick_body = None
        self.window = chrome.PanelWindow(root)
        pearl.set_window_icon(root)
        self.window.mode(True)
        root.bind("<Escape>", lambda e: root.destroy())
        root.bind("<FocusOut>", self.blur)
        root.bind("<ButtonPress-1>", self.press)
        root.bind("<ButtonRelease-1>", self.release)
        root.bind("<B1-Motion>", self.drag)
        root.bind("<MouseWheel>", self.scroll)
        self.defer_blur = time.monotonic()+.65
        self.poll_quota()
        self.poll_tasks()
        self.redraw()
        self.window.show(True)
        root.after_idle(root.focus_force)
        root.after(100, self.receive)
        root.after(1000, self.check_screen)

    def tr(self, zh, en):
        return en if self.prefs.get("language") == "en" else zh

    def s(self, value):
        return round(value*self.scale)

    def save(self, **changes):
        try:
            self.prefs = prefs.save(**changes)
        except OSError:
            messagebox.showerror("Quota Pulse", self.tr("设置保存失败", "Unable to save settings"))
        self.root.after_idle(self.redraw)

    def launch(self, kind, fn):
        if kind in self.pending:
            return
        self.pending.add(kind)
        def worker():
            try:
                result = fn()
            except Exception:
                result = None
            self.replies.put((kind, result))
        threading.Thread(target=worker, daemon=True).start()

    def toggle_history(self):
        self.history_cycle = None
        self.history_mode = not self.history_mode
        self.redraw(reset=True)

    def refresh(self):
        if self.busy:
            return
        self.busy = True
        if self.usage:
            self.usage.update(force=True)
        self.launch("request", quota_service.request_refresh)
        if self.page in ("companion","settings"):
            self.refresh_button.configure(text=self.tr("刷新中…","Updating…"))
        else:
            self.redraw()

    def poll_quota(self):
        ticket = self.ticket
        def read():
            done = ticket and quota_service.refresh_finished(ticket)
            status = quota_service.read_status()
            scope = account.current_scope()
            if status and status.get("scope") != scope:
                status = None
            return scope, status, ticket if done else None
        self.launch("quota", read)
        self.root.after(750 if self.busy else 1500, self.poll_quota)

    def load_history(self):
        scope = self.scope
        if scope:
            self.launch("history", lambda: (scope, samples.history(data.load_history)))

    def apply_quota(self, reply):
        scope, status, completed = reply
        switched = scope != self.scope
        if switched:
            self.scope = scope
            self.contexts = {}
            self.history = {300: [], 10080: []}
            self.load_history()
        if completed and completed == self.ticket:
            self.ticket = None
            self.busy = False
            if status and time.time_ns()-completed[1] >= quota_service.TIMEOUT*10**9:
                status=dict(status,error=True)
        latest = status or data._quota({}, None, "none", bool(completed), scope)
        changed = switched or latest != self.data
        if changed:
            self.data = latest
            samples.include_current(self.history, latest)
        return changed or bool(completed)

    def recheck_tasks(self):
        if self.connected or self.monitor == "checking":
            return
        self.monitor = "checking"
        self.launch("tasks", data.task_snapshot)
        self.redraw()

    def poll_tasks(self):
        self.launch("tasks", data.task_snapshot)
        self.launch("contexts", lambda:(account.current_scope(), self.context_reader.read()))
        if self.page in ("companion","settings"):
            # The tray companion's context menu can toggle focus independently.
            latest = prefs.read()
            if latest != self.prefs:
                self.prefs = latest
                self.redraw()
        self.root.after(4000, self.poll_tasks)

    def receive(self):
        # Batch results arriving during a transition. Keep controls alive
        # until the pointer has finished the current click or drag.
        if self.page == "quick" and (self.reveal.timer is not None or self.offset is not None):
            self.root.after(60, self.receive)
            return
        changed = False
        if self.approval_pending != bool(self.approval[0]):
            self.approval_pending = bool(self.approval[0])
            changed = self.page in ("quick","tasks","overview")
        try:
            while True:
                key, value = self.replies.get_nowait()
                self.pending.discard(key)
                if key in ("quota", "history", "request"):
                    # Login may have changed since the worker enqueued this reply.
                    active = account.current_scope()
                    switched = active != self.scope
                    if switched:
                        self.ticket = None
                        self.busy = False
                        changed |= self.apply_quota((active, None, None))
                    if value and value[0] != active:
                        if key == "history" and not switched:
                            self.load_history()
                        continue
                if key == "contexts":
                    rows = value[1] if value and value[0] == account.current_scope() else {}
                    if rows != self.contexts:
                        self.contexts = rows
                        changed |= self.page in ("quick","tasks","overview")
                elif key == "tasks":
                    previous = self.monitor, self.tasks
                    self.monitor, self.tasks = value or ("unconfirmed", [])
                    self.connected = self.monitor == "online"
                    self.task_checked = time.time()
                    if self.page == "tasks" or previous != (self.monitor, self.tasks):
                        changed |= self.page in ("quick","tasks","overview") or isinstance(self.usage,workspace_view.Workspace)
                elif key == "history":
                    if value:
                        self.history = value[1]
                        samples.include_current(self.history, self.data)
                        changed |= self.page in ("quick","analytics","overview")
                elif key in ("quota","request"):
                    if key == "request" and value:
                        self.ticket = value
                        continue
                    if value:
                        if not self.apply_quota(value):
                            continue
                    else:
                        self.busy = False
                        self.ticket = None
                        self.data["error"] = True
                    if not self.busy and self.page in ("companion","settings"):
                        self.refresh_button.configure(text=self.tr("刷新额度","Refresh quota"))
                    changed |= self.page in ("quick","overview","analytics","tasks") or isinstance(self.usage,workspace_view.Workspace)
        except Empty:
            pass
        self.root.after(120, self.receive)
        if changed or (hasattr(self, "logo_state") and
                       self.logo_state != workspace_view.panel_logo(self, time.time())):
            self.redraw()

    def press(self, e):
        if (self.page == "quick" and isinstance(e.widget,(tk.Label,tk.Frame,tk.Canvas))
                and not isinstance(e.widget,chrome.Scrollbar) and e.widget.cget("cursor") != "hand2"):
            self.offset = e.x_root-self.root.winfo_x(), e.y_root-self.root.winfo_y()

    def drag(self, e):
        if self.offset and self.page == "quick":
            x,y = e.x_root-self.offset[0], e.y_root-self.offset[1]
            height = self.root.winfo_height()
            screen = monitors.at(e.x_root,e.y_root)
            x,y = monitors.clamp(screen.work,x,y,self.popup_width,height)
            self.window.position(x,y,self.popup_width,height)

    def release(self, e):
        if self.offset is not None:
            self.offset = None
            self.follow_screen(monitors.at(e.x_root,e.y_root))

    def follow_screen(self, screen):
        """Adapt to work-area changes without rebuilding controls during a drag."""
        changed = bytes(self.screen.work) != bytes(screen.work) or bytes(self.screen.monitor) != bytes(screen.monitor)
        self.screen = screen
        rect = self.window.bounds()
        if rect is None:
            return
        area = screen.work
        outside = (rect.right <= area.left or rect.left >= area.right or
                   rect.bottom <= area.top or rect.top >= area.bottom)
        if self.page == "quick":
            if changed or outside:
                self.redraw()
        elif outside or (changed and (rect.top < area.top or rect.top >= area.bottom-self.s(30)
                                      or rect.right-rect.left > area.right-area.left
                                      or rect.bottom-rect.top > area.bottom-area.top)):
            # Leave intentionally straddling Hub windows alone when their title is reachable.
            w = min(rect.right-rect.left,area.right-area.left)
            h = min(rect.bottom-rect.top,area.bottom-area.top)
            x,y = monitors.clamp(area,rect.left,rect.top,w,h)
            self.window.position(x,y,w,h)

    def check_screen(self):
        self.root.after(1000,self.check_screen)
        if self.offset is None and self.root.state()=="normal" and self.reveal.timer is None:
            self.follow_screen(monitors.for_window(self.window.handle))

    def blur(self, e):
        if self.page == "quick" and time.monotonic()>self.defer_blur:
            self.root.after(180, self.check_focus)

    def check_focus(self):
        if self.page == "quick" and self.root.focus_displayof() is None:
            if self.drawer_view and self.drawer_view.owns_focus():
                self.root.after(220,self.check_focus)
                return
            self.root.destroy()

    def scroll(self, e):
        if self.canvas and self.canvas.yview() != (0.,1.):
            self.canvas.yview_scroll(-1 if e.delta>0 else 1, "units")

    def toggle_expand(self):
        self.expanded = not self.expanded
        if self.drawer_view:
            self.drawer_view.update()
            if self.extra:
                self.reveal.toggle(self.expanded, self.prefs.get("reduced",False))
            return
        self.expand_button.configure(text=self.tr("收起","Compact") if self.expanded else self.tr("展开","Expand"))
        if not self.extra:
            self.redraw()
            # On a short display the entire new section can be below the fold.
            y = 0
            if self.expanded:
                y = self.stacked_drawer.winfo_rooty() - self.quick_body.winfo_rooty()
            self.canvas.yview_moveto(y / max(1,self.quick_body.winfo_height()))
            return
        self.reveal.toggle(self.expanded, self.prefs.get("reduced",False))

    def start_quick(self):
        # An opaque, theme-matched first frame covers WebView initialization.
        # Anchor to the visible region even when the trend strip is clipped.
        splash=tk.Frame(self.root,bg=self.surface)
        splash.place(relwidth=1,relheight=1)
        mark=tk.Frame(splash,bg=self.surface)
        mark.place(relx=.5,x=self.extra//2,rely=.5,anchor="center")
        pearl.identity_mark(mark,self).pack(side="left",padx=(0,self.s(7)))
        self.label(mark,self.tr("正在打开快捷面板…","Opening quick panel…"),10,self.muted,side="left")
        self.drawer_view=workspace_view.Workspace(self.root,self,"quick")
        self.drawer_view.cover=splash

    def open_history(self, cycle=None):
        self.history_cycle = cycle
        self.go("analytics",history=True)

    def go(self, page, history=False):
        self.offset = None
        if page == self.page or (page not in TABS and page != "quick"):
            return
        switching = (self.page == "quick") != (page == "quick")
        if switching:
            self.screen = monitors.for_window(self.window.handle)
            if self.root.state() == "zoomed":
                self.root.state("normal")
            self.root.withdraw()
            self.reveal.clear()
            self.quick_body = None
            self.window.mode(page == "quick")
            self.placed = False
            self.defer_blur = time.monotonic()+.5
        self.page = page
        self.history_mode = history
        self.redraw(reset=True)
        if switching:
            self.window.show(page == "quick")
        self.sync_titlebar()
        self.root.lift()
        self.root.focus_force()

    def sync_titlebar(self):
        if self.page == "quick" or not self.root.winfo_ismapped():
            return
        chrome.sync(self.root)
        hwnd = wintypes.HWND(chrome.hwnd(self.root))
        dark = wintypes.BOOL(self.prefs["theme"] == "dark")
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))

    def label(self, parent, text, size=10, color=None, bold=False, **pack):
        label = tk.Label(parent,text=text,bg=parent["bg"],fg=color or self.text,
                 font=("Microsoft YaHei UI",size,"bold" if bold else "normal"),
                 anchor="w")
        label.pack(**(pack or {"anchor":"w"}))
        return label

    def button(self, parent, text, command, active=False, **pack):
        control = tk.Button(parent,text=text,command=command,font=("Microsoft YaHei UI",10),
                  relief="flat", bd=0, bg=self.lav if active else self.elevated,
                  fg=self.bg if active else self.text,activebackground=self.border,
                  activeforeground=self.text, padx=self.s(12),pady=self.s(7),
                  anchor="w",cursor="hand2")
        control.pack(**pack)
        if not active:
            control.bind("<Enter>",lambda _:control.configure(bg=self.border))
            control.bind("<Leave>",lambda _:control.configure(bg=self.elevated))
        return control

    def bind_reading(self, update):
        self.readings.append(update)
        update(time.time())

    def redraw(self, reset=False):
        self.logo_state = workspace_view.panel_logo(self, time.time())
        brand_key = self.prefs["theme"], self.logo_state
        if getattr(self, "_brand_key", None) != brand_key:
            self._brand_key = brand_key
            if getattr(self, "brand_widget", None) and self.brand_widget.winfo_exists():
                pearl.update_mark(self.brand_widget, self.logo_state)
        (self.bg,self.surface,self.text,self.muted,self.lav,self.mint,self.gold,self.rose,
         self.border,self.elevated,self.subtle) = (
            PALETTES.get(self.prefs["theme"], PALETTES["dark"]))
        root=self.root
        pos = self.canvas.yview()[0] if self.canvas and not reset and self.canvas.yview() else 0
        compact=self.page=="quick"
        area=self.screen.work
        avail_w,avail_h=area.right-area.left-24,area.bottom-area.top-24
        if compact:
            colors = QUICK_COLORS.get(self.prefs["theme"], QUICK_COLORS["dark"])
            (self.surface,self.elevated,self.text,self.muted,self.subtle,self.lav,self.mint,
             self.gold,self.rose,self.border,self.soft_border,self.hover,self.active) = (
                colors[name] for name in ("bg-panel","bg-elevated","text-primary","text-secondary",
                    "text-muted","accent-wk","accent-5h","accent-gold","accent-rose",
                    "border-strong","border-subtle","bg-hover","bg-active"))
            self.bg = self.surface
            self.popup_width,self.popup_height,self.extra = popup_geometry(
                self.scale,area.right-area.left,area.bottom-area.top,
                self.screen.monitor.bottom-self.screen.monitor.top)
        web_quick=compact and not self.native_workspace and not self.native_quick
        key = (self.page, self.prefs["theme"], self.prefs["language"], self.extra if compact else None,
               self.history_mode, bool(quick.week_only(self.data)) if not web_quick and self.page in ("quick","overview") else False)
        shell = not self.native_workspace and not compact
        # Keep the Lucian rail and its spring movement alive across pages.
        # The native layout underneath remains available if WebView2 fails.
        if isinstance(self.usage,workspace_view.Workspace) and self.usage.process and not self.usage.closed:
            if shell:
                if self.view_key and self.view_key[1]!=key[1]:
                    self.titlebar.destroy()
                    self.titlebar=chrome.caption(self)
                    self.titlebar.pack(before=self.stage)
                    self.sync_titlebar()
                self.view_key=key
                self.usage.page="history" if self.history_mode else self.page
                self.usage.update()
                return
            self.view_key=None
        if key == self.view_key and self.usage and not self.usage.closed:
            self.usage.update()
            self.refresh_button.configure(text=self.tr("刷新中…","Updating…") if self.busy else self.tr("刷新额度","Refresh quota"))
            return
        if key == self.view_key and self.page in ("quick","overview","tasks"):
            now = time.time()
            for update in self.readings:
                update(now)
            if compact:
                if self.drawer_view:
                    self.drawer_view.update()
                root.update_idletasks()
                self.size_popup()
            else:
                self.refresh_button.configure(text=self.tr("刷新中…","Updating…") if self.busy else self.tr("刷新额度","Refresh quota"))
            return
        self.readings.clear()
        if self.drawer_view:
            self.drawer_view.close()
            self.drawer_view=None
        if self.usage:
            self.usage.close()
            self.usage = None
        previous = self.view_key
        self.view_key = key
        reuse = (not compact and previous and previous[0] != "quick"
                 and previous[1:] == key[1:])
        old = self.viewport if reuse else None
        w=min(avail_w,self.s(1350 if self.page=="analytics" else 1010))
        if not reuse:
            for child in root.winfo_children():
                child.destroy()
            root.configure(bg=self.bg)
            if not compact:
                self.titlebar=chrome.caption(self)
                self.stage=tk.Frame(root,bg=self.bg)
                self.stage.pack(fill="both",expand=True)
                self.nav = hub.navigation(self.stage,self,TABS)
                head = tk.Frame(self.stage,bg=self.bg)
                head.pack(fill="x",padx=self.s(19),pady=(self.s(18),self.s(15)))
                self.heading = self.label(head,"",16,self.text,True,side="left")
                self.refresh_button = self.button(head,"",self.refresh,side="right")
                self.history_button = self.button(head,"",self.toggle_history,side="right")
                self.history_button.pack_forget()
                self.content = tk.Frame(self.stage,bg=self.bg)
                self.content.pack(fill="both",expand=True)
        viewport = root
        if not compact:
            # Lay out the next page behind the visible one before swapping.
            viewport = self.viewport = tk.Frame(self.content,bg=self.bg)
            if old is not None:
                viewport.lower(old)
            viewport.place(relwidth=1,relheight=1)
            self.heading.configure(text=self.tr(*TABS[self.page]))
            if self.page == "analytics":
                self.history_button.configure(text=self.tr("返回仪表","Dashboard") if self.history_mode
                                              else self.tr("额度历史","Quota history"))
                self.history_button.pack(side="right",padx=self.s(10))
            else:
                self.history_button.pack_forget()
            self.refresh_button.configure(text=self.tr("刷新中…","Updating…") if self.busy else self.tr("刷新额度","Refresh quota"))
            if reuse and previous[0] != self.page:
                self.nav[previous[0]]()
                self.nav[self.page]()
        if web_quick:
            self.canvas=None
            self.start_quick()
            root.update_idletasks()
            self.size_popup()
            return
        scroll=chrome.Scrollbar(viewport,self)
        c=self.canvas=tk.Canvas(viewport,bg=self.bg,highlightthickness=0,yscrollcommand=scroll.set)
        scroll.command=c.yview
        c.pack(side="left",fill="both",expand=True)
        body=tk.Frame(c,bg=self.bg)
        frame=c.create_window(0,0,anchor="nw",window=body)
        def fit(e):
            if e.widget is c:
                c.itemconfigure(frame,width=e.width)
            c.configure(scrollregion=c.bbox("all"))
            if body.winfo_height()>c.winfo_height()+2 and c.winfo_height()>1:
                if not scroll.winfo_manager():
                    scroll.pack(side="right",fill="y",before=c)
            elif body.winfo_height()<=c.winfo_height():
                scroll.pack_forget()
        c.bind("<Configure>",fit)
        body.bind("<Configure>",fit)
        if compact:
            quick.render(body,self)
            self.quick_body = body
            root.update_idletasks()
            self.size_popup()
            return
        else:
            body.configure(padx=self.s(19))
            if self.page=="analytics":
                if self.history_mode:
                    analytics.render(body,self)
                elif not shell:
                    self.usage = usage_view.UsageView(viewport,self)
            elif self.page=="companion":
                if not shell:
                    companion.render(body,self)
            elif self.page=="settings":
                self.settings(body)
            else:
                if self.page=="overview":
                    hub.overview(body, self)
                tasks.render(body, self)
            if shell:
                self.usage=workspace_view.Workspace(self.stage,self,"history" if self.history_mode else self.page)
        root.update_idletasks()
        h=min(avail_h,self.s(955 if self.page=="analytics" else 680))
        if not self.placed:
            x=max(area.left,(area.right+area.left-w)//2)
            y=max(area.top,(area.bottom+area.top-h)//2)
            root.geometry(f"{w}x{h}+{x}+{y}")
            root.update_idletasks()
            # Tk geometry requests client dimensions; bound the actual native
            # frame as well, especially on shorter secondary displays.
            rect = self.window.bounds()
            if rect is not None:
                outer_w = min(rect.right-rect.left,avail_w)
                outer_h = min(rect.bottom-rect.top,avail_h)
                self.window.position((area.left+area.right-outer_w)//2,
                                     (area.top+area.bottom-outer_h)//2,outer_w,outer_h)
            self.placed=True
        root.update_idletasks()
        c.yview_moveto(pos)
        if old is not None:
            viewport.lift()
            root.update_idletasks()
            old.destroy()
        self.sync_titlebar()

    def size_popup(self):
        root,area,w=self.root,self.screen.work,self.popup_width
        h=self.popup_height
        rect = self.window.bounds() if self.placed else None
        right = rect.right if rect else area.right-self.s(12)
        bottom = rect.bottom if rect else area.bottom-self.s(12)
        x,y = monitors.clamp(area,right-w,bottom-h,w,h)
        if rect is None or (x,y,x+w,y+h)!=(rect.left,rect.top,rect.right,rect.bottom):
            if not self.placed:
                root.geometry(f"{w}x{h}+{x}+{y}")
                root.update_idletasks()
            self.window.position(x,y,w,h)
            self.placed=True
            root.update_idletasks()
        self.reveal.layout(w,h,self.extra,self.expanded,radius=self.s(12))

    def jump(self, ident):
        try:
            os.startfile(thread_url(ident))
        except (ValueError,OSError):
            messagebox.showwarning("Quota Pulse",self.tr("暂时无法打开此对话","Unable to open this chat"))

    def settings(self, parent):
        tr,s = self.tr,self.s

        def section(zh,en):
            head = tk.Frame(parent,bg=self.bg)
            head.pack(fill="x",pady=(s(14),s(7)))
            self.label(head,tr(zh,en),10,self.lav,True,side="left")
            tk.Frame(head,bg=self.border,height=1).pack(side="left",fill="x",expand=True,padx=(s(14),0))

        def choice(key,title,options):
            row=tk.Frame(parent,bg=self.surface,padx=s(16),pady=s(9))
            row.pack(fill="x",pady=1)
            self.label(row,tr(*title),10,self.text,side="left")
            Tabs(row,self,[(v,tr(zh,en)) for v,zh,en in options],
                 self.prefs.get(key),lambda value:self.save(**{key:value})).pack(side="right")

        section("外观与语言","Appearance & language")
        choice("theme",("主题","Theme"),[("dark","深色","Dark"),("light","浅色","Light")])
        choice("language",("语言","Language"),[("zh","简体中文","简体中文"),("en","English","English")])
        section("任务栏与通知","Tray & notifications")
        choice("tray_mode",("托盘显示","Tray icon"),[("dual","双环","Dual"),("short","5 小时","5 hours"),
                                                  ("weekly","每周","Weekly"),("auto","自动最低","Lowest"),("logo","Logo","Logo")])
        choice("tray_tip",("双环悬停提示","Tray tooltip"),[("custom","星环浮层","Pulse"),("native","系统文字","System")])
        choice("quiet",("低额度通知","Low quota alerts"),[(False,"开启","On"),(True,"静音","Mute")])
        choice("context_lead",("预计压缩前提醒","Before compaction"),
               [(0,"关闭","Off")]+[(n*1000,f"{n}K",f"{n}K") for n in (10,20,30)])
        choice("unlimited_if_missing",("未返回周额度时显示","Missing weekly limit"),
               [(False,"未知","Unknown"),(True,"无限（手动）","Unlimited (manual)")])
        section("桌面伙伴","Companion")
        choice("pet_visible",("显示桌宠","Show companion"),[(True,"显示","Show"),(False,"隐藏","Hide")])
        choice("focus",("专注模式 · 隐藏状态胶囊","Focus · Hide status"),[(False,"关闭","Off"),(True,"开启","On")])
        choice("reduced",("减少动效","Reduce motion"),[(False,"关闭","Off"),(True,"开启","On")])
        self.button(parent,tr("动作预览与行为设置  →","Motion & behavior  →"),
                    lambda:self.go("companion"),anchor="w",pady=s(10))
        self.label(parent, "Quota Pulse v1.0.2-r5   ·   Myerscode1\n"
                   + tr("角色原设计","Character design") + " · ZipZipPipe",
                   9, self.muted, anchor="w", pady=s(12))


if __name__=="__main__":
    pearl.set_app_id()
    ctypes.windll.user32.SetProcessDPIAware()
    window=tk.Tk()
    Panel(window)
    window.mainloop()
