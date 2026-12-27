"""Local turn list shared by the overview and task center."""
from datetime import datetime
import time
import tkinter as tk
from type_b.quick import status_badge


LABELS = {"working": ("运行中", "Running"), "interaction": ("等你处理", "Needs you"),
          "completed": ("已完成", "Done"), "failed": ("失败", "Failed"),
          "interrupted": ("已中断", "Stopped")}


def monitor_message(app):
    reason = getattr(app, "monitor", "unconfirmed")
    messages = {
        "online": ("已连接", "Connected"),
        "checking": ("正在连接 Codex…", "Connecting to Codex…"),
        "no_host": ("未检测到 Codex 桌面客户端", "Codex desktop not detected"),
        "host_conflict": ("检测到多个桌面端任务服务，暂时无法确定当前会话", "Multiple desktop task servers detected"),
        "no_history": ("尚未找到本机任务记录", "No local task history found"),
        "schema": ("当前任务记录格式不兼容", "Unsupported task history format"),
        "history": ("暂时无法读取本机任务记录", "Cannot read local task history"),
        "timeout": ("检测 Codex 进程超时", "Codex process check timed out"),
        "probe_failed": ("无法查询 Codex 进程", "Could not query Codex processes"),
        "denied": ("当前权限不足，无法检测任务", "Task monitoring access denied"),
        "unconfirmed": ("暂时无法确认本机任务状态", "Local task status unavailable"),
    }
    return app.tr(*messages.get(reason, messages["unconfirmed"]))


def elapsed(task, now):
    milliseconds = task.get("duration_ms")
    if isinstance(milliseconds, (int, float)) and milliseconds >= 0:
        seconds = int(milliseconds / 1000)
    else:
        end = now if task["status"] in ("working", "interaction") else task.get("finished")
        start = task.get("started")
        if not isinstance(start, (int, float)) or not isinstance(end, (int, float)) or end < start:
            return "—"
        seconds = int(end - start)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


def _row(parent, app, task):
    tr, s = app.tr, app.s
    row = tk.Frame(parent, bg=app.surface, padx=s(16), pady=s(10))
    row.pack(fill="x")
    tk.Frame(parent,bg=app.border,height=1).pack(fill="x")
    status = task["status"]
    color = {"interaction": app.gold, "working": app.mint, "failed": app.rose}.get(status, app.muted)
    control = app.button(row, tr("打开 ↗", "Open ↗"), lambda: app.jump(task["thread_id"]), side="right")
    control.configure(bg=app.elevated, fg=app.lav, activebackground=app.border)
    control.bind("<Enter>", lambda _: control.configure(bg=app.border))
    control.bind("<Leave>", lambda _: control.configure(bg=app.elevated))
    state = tk.Frame(row, bg=app.surface, width=s(112))
    badge = status_badge(state, app, tr(*LABELS[status]), color)
    state.configure(height=badge.winfo_reqheight())
    state.pack(side="left", padx=(0,s(8)))
    state.pack_propagate(False)
    # The fixed column keeps titles aligned across rows with different statuses.
    badge.pack(anchor="w")
    info = tk.Frame(row, bg=app.surface)
    info.pack(fill="x", expand=True)
    title = task.get("title") or tr("本机会话", "Local chat") + " · " + task["thread_id"][-6:]
    app.label(info, title, 10, app.text, fill="x")
    try:
        stamp = datetime.fromtimestamp(task["started"]).strftime("%m-%d %H:%M")
    except (TypeError, OSError, OverflowError, ValueError):
        stamp = "—"
    project = task.get("project") or tr("未知项目", "Unknown project")
    if len(project) > 24:
        project = project[:23] + "…"
    prefix = "  ·  ".join((project, task.get("model") or "Codex", stamp))
    meta = tk.Label(info, bg=app.surface, fg=app.muted, font=("Microsoft YaHei UI", 9), anchor="w")
    meta.pack(fill="x")

    def tick():
        meta.configure(text=prefix + "  ·  " + elapsed(task, time.time()))
        if status in ("interaction", "working"):
            tick_id[0] = meta.after(1000, tick)

    tick_id = [None]
    meta.bind("<Destroy>", lambda _: meta.after_cancel(tick_id[0]) if tick_id[0] else None)
    tick()


def render(parent, app):
    tr = app.tr
    short = app.page == "overview"
    header = tk.Frame(parent, bg=app.bg)
    header.pack(fill="x", pady=(0,app.s(6)))
    app.label(header, tr("最近任务", "Recent tasks") if short else tr("本机 Codex 会话", "Local Codex chats"),
              11, app.text, True, side="left")
    if short:
        app.button(header, tr("所有任务 →", "All tasks →"), lambda: app.go("tasks"), side="right")
    listing = tk.Frame(parent,bg=app.bg)
    listing.pack(fill="x")
    previous = None

    def update(now):
        nonlocal previous
        state = (app.approval_pending,getattr(app, "monitor", app.connected),app.tasks[:4] if short else app.tasks)
        if previous == state:
            return
        previous = state
        for child in listing.winfo_children():
            child.destroy()
        if app.approval_pending:
            app.label(listing, tr("等待授权 · 点击桌宠返回 Codex", "Approval needed · Click the companion to return to Codex"),
                      10, app.gold)
        if not app.connected:
            line = tk.Frame(listing, bg=app.bg)
            line.pack(fill="x")
            app.label(line, monitor_message(app), 10, app.muted, side="left")
            if getattr(app, "monitor", None) != "checking":
                app.button(line, tr("重新检测", "Retry"), app.recheck_tasks, side="right")
                app.label(listing, tr("实时任务暂停，自动重试中。额度单独更新。",
                                      "Live tasks paused. Retrying automatically. Quota updates separately."), 10, app.muted)
        elif not app.tasks:
            app.label(listing, tr("暂无任务", "No recent tasks"), 10, app.muted)
        for task in app.tasks[:4] if short else app.tasks:
            _row(listing, app, task)

    app.bind_reading(update)
