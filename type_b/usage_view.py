"""Embedded WebView2 for the native analytics tab, with a scoped stdio bridge."""
import base64
import json
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import threading
import time
import tkinter as tk

from type_b import account, prefs, usage_data

ROOT = Path(__file__).resolve().parent
UI = ROOT / 'dashboard'
HOST = UI / 'runtime' / 'UsageHost.exe'


def document():
    html = (UI/'index.html').read_text(encoding='utf-8')
    assets = dict(STYLE=(UI/'dashboard.css').read_text(encoding='utf-8'),
                  SCRIPT='\n'.join((UI/name).read_text(encoding='utf-8') for name in
                                   ('dial.js', 'controls.js', 'charts.js', 'details.js')),
                  LOGO=(ROOT/'quota-pulse.svg').read_text(encoding='utf-8'),
                  PET=base64.b64encode((ROOT.parent/'motion/pearl-dragon/idle-01.png').read_bytes()).decode())
    for name, value in assets.items():
        html = html.replace('__'+name+'__', value)
    return html


class UsageView:
    cover = None

    def show_loading(self, text):
        # Keep the placeholder above the native WebView until its first paint.
        app = self.app
        self.cover = tk.Frame(self.frame.master, bg=app.bg)
        self.cover.place(relwidth=1, relheight=1)
        self.cover.lift()
        block = tk.Frame(self.cover, bg=app.bg)
        block.place(relx=.5, rely=.48, anchor="center")
        tk.Label(block, text=text, fg=app.muted, bg=app.bg,
                 font=("Microsoft YaHei UI", 10)).pack(pady=app.s(9))
        track = tk.Frame(block, width=app.s(144), height=app.s(3), bg=app.border)
        track.pack()
        tk.Frame(track, bg=app.lav).place(relx=.35, relwidth=.3, relheight=1)

    def hide_loading(self):
        if self.cover is not None:
            self.cover.destroy()
            self.cover = None

    def __init__(self, parent, app):
        self.frame = tk.Frame(parent, bg=getattr(app, "bg", "#10111a"))
        self.frame.place(relwidth=1, relheight=1)
        self.frame.lift()
        self.app = app
        self.messages, self.outgoing = Queue(), Queue()
        self.scope = self.painted = None
        self.stats = {}
        self.cached_sources = set()
        self.loading = set()
        self.session = self.next_collect = self.next_check = 0
        self.closed = False
        self.started = time.monotonic()
        self.process = None
        self.frame.bind("<Destroy>", self.close)
        self.timer = self.frame.after_idle(self.start)
        self.day = None

    document = staticmethod(document)

    def start(self):
        if self.closed:
            return
        try:
            self.process = subprocess.Popen(
                [str(HOST), str(self.frame.winfo_id()), str(os.getpid())],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW)
            self.outgoing.put(base64.b64encode(self.document().encode()))
        except OSError:
            self.fail()
            return
        for target, channel in ((self.reader, self.messages), (self.writer, self.outgoing)):
            threading.Thread(target=target, args=(self.process, channel), daemon=True).start()
        self.update()
        self.tick()

    @staticmethod
    def reader(process, messages):
        with process.stdout as stream:
            try:
                for line in stream:
                    message = json.loads(line)
                    if isinstance(message, dict) and message.get('action') in ('painted','history','save','failed','workspace'):
                        messages.put(message)
            except (OSError, ValueError):
                pass
        messages.put(dict(action="failed"))

    @staticmethod
    def writer(process, outgoing):
        with process.stdin as stream:
            try:
                while True:
                    item = outgoing.get()
                    if item is None:
                        return
                    stream.write(item+b"\n")
                    stream.flush()
            except OSError:
                pass

    def close(self, event=None):
        self.hide_loading()
        if self.closed:
            return
        self.closed = True
        self.frame.after_cancel(self.timer)
        self.outgoing.put(None)

    def fail(self):
        self.close()
        if self.app.page == 'analytics' and self.app.usage is self:
            self.app.history_mode = True
            self.app.redraw()

    @staticmethod
    def collect(scope, source, session, messages):
        try:
            result = usage_data.collect(scope, source)
        except Exception:
            result = None
        messages.put(dict(action='stats', source=source, result=result, session=session))

    def update(self, force=False, error=False):
        if self.closed or self.process is None:
            return
        app = self.app
        now = time.time()
        scope = app.scope
        day = time.strftime("%Y-%m-%d", time.localtime(now))
        if self.scope != scope or self.day != day:
            self.day = day
            self.scope = scope
            self.session += 1
            self.stats = usage_data.cached(scope, now)
            self.cached_sources = set(self.stats)
            self.loading.clear()
            self.next_collect = 0
        if force:
            self.next_collect = 0
        if scope and now >= self.next_collect:
            self.next_collect = now + 60
            for source in usage_data.SOURCES:
                if source not in self.loading:
                    self.loading.add(source)
                    threading.Thread(target=self.collect, args=(scope,source,self.session,self.messages),
                                     name="usage-"+source, daemon=True).start()
        for source, item in list(self.stats.items()):
            if not 0 <= now-item["at"] < usage_data.CACHE_TTL:
                self.stats.pop(source)
                self.cached_sources.discard(source)
        state = usage_data.snapshot(app, now, self.stats, self.loading, self.cached_sources)
        state.update(session=self.session, error=error, theme=app.prefs.get("theme","dark"),
                     logo=getattr(app,"logo_state","normal"))
        self.outgoing.put(json.dumps(state, allow_nan=False).encode())

    def tick(self):
        if self.closed:
            return
        app = self.app
        try:
            while True:
                msg = self.messages.get_nowait()
                action = msg.get('action')
                if action == 'failed':
                    self.fail()
                    return
                if action == 'painted':
                    self.hide_loading()
                    self.painted = msg
                if action == 'history':
                    app.toggle_history()
                    return
                if action == 'stats':
                    source = msg.get('source')
                    if msg.get('session') != self.session or source not in self.loading:
                        continue
                    self.loading.remove(source)
                    if self.scope != account.current_scope():
                        continue
                    result = msg.get('result')
                    if result and result['day'] == self.day and result['scope'] == self.scope:
                        self.stats[source] = result
                        self.cached_sources.discard(source)
                    elif source in self.stats:
                        self.cached_sources.add(source)
                    self.update()
                if action == 'save':
                    try:
                        ok = msg.get('session') == self.session and usage_data.commit(self.scope,msg)
                    except (OSError,ValueError,TypeError):
                        ok = False
                    app.prefs = prefs.read()
                    self.update(error=not ok)
        except Empty:
            pass
        now = time.monotonic()
        if not self.painted and now-self.started > 16:
            self.fail()
            return
        if now >= self.next_check:
            self.next_check = now+1
            options = prefs.read()
            if (options != app.prefs or self.day != time.strftime("%Y-%m-%d")
                    or (app.scope and time.time() >= self.next_collect)):
                app.prefs = options
                self.update()
        self.timer = self.frame.after(90, self.tick)
