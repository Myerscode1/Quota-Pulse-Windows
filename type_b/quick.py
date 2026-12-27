"""Type B quick panel and reusable orbital quota gauge."""

import math
from dataclasses import dataclass, replace
from bisect import bisect_left, bisect_right
import time
import tkinter as tk
from tkinter import font as tkfont
from datetime import datetime
from type_b.pearl import identity_mark
from type_b.workspace import track, mix
from type_b import backtest, budget, forecast, rings, context_usage


PERIODS = (("five_hour", 5 * 3600), ("weekly", 7 * 86400))


def _time_percent(reset, seconds, now):
    return None if reset is None else max(0, min(100, (reset - now) / seconds * 100))


def unlimited(app, key):
    data = app.data
    return key == "weekly" and data.get("weekly") is None and (
        data.get("weekly_unlimited") is True or (
            data.get("weekly_present") is False and data.get("five_hour") is not None
            and app.prefs.get("unlimited_if_missing") is True))


def _percent(value):
    return "—" if value is None else f"{value:g}%"


def _stamp(value):
    return "—" if value is None else datetime.fromtimestamp(value).strftime("%m-%d %H:%M")


def week_only(data):
    return (data.get("five_hour") is None and data.get("plan_type") == "pro"
            and (data.get("weekly") is not None or data.get("weekly_unlimited")))


def orbit(parent, app, size=196, *, hero=False, options=None):
    """Return an unpacked gauge. Arcs advance clockwise from twelve o'clock."""
    canvas = tk.Canvas(parent, width=app.s(size), height=app.s(size),
                       bg=parent.cget("bg"), highlightthickness=0, bd=0)
    scale = app.s(size) / 200
    center = 100 * scale
    face = canvas.create_image(0,0,anchor="nw")
    lines = [canvas.create_text(center,y*scale) for y in ((100,) if hero else (77,98,116,133))]
    previous = None

    def update(now):
        nonlocal previous
        bands = []
        labels = []
        for (key,_),radius,width,accent in (
                (PERIODS[1],81 if hero else 77,9,app.lav),
                (PERIODS[0],57 if hero else 54,9 if hero else 8,app.mint)):
            value = app.data.get(key)
            reset = app.data.get(key+"_reset")
            if reset and reset <= now:
                value = reset = None
            if unlimited(app,key):
                bands.append((radius,width,None,accent,None))
                labels.append(("∞",accent))
                continue
            color = app.muted if value is None else app.rose if value<=10 else accent
            prefs = app.prefs if options is None else options
            position = budget.marker(app.data, prefs, now, key)
            bands.append((radius,width,value,color,position))
            labels.append((_percent(value),color))
        if bands == previous:
            return
        single = week_only(app.data)
        blob = rings.raster(app.s(size),canvas["bg"],app.border,app.gold,
                            tuple(bands[:1] if single else bands))
        photo = tk.PhotoImage(master=canvas,data=blob,format="ppm")
        canvas.itemconfigure(face,image=photo)
        canvas.photo = photo
        if previous is None or [b[2:4] for b in bands] != [b[2:4] for b in previous]:
            items = [labels[1],(app.tr("5 小时","5 hours"),app.muted),
                     labels[0],(app.tr("每周","Weekly"),app.muted)]
            if single and not hero:
                items = [("",app.muted),("",app.muted),labels[0],(app.tr("每周","Weekly"),app.muted)]
            if hero:
                show_week = bands[1][2] is None and bands[0][2] is not None
                items = [(labels[0 if show_week else 1][0], app.text)]
            positions = (100,) if hero else (77,98,94,119) if single else (77,98,116,133)
            for item,(value,color),points,y in zip(lines,items,(22,8,21 if single else 14,8),positions):
                canvas.coords(item,center,y*scale)
                family, weight = ("Segoe UI","bold") if points>8 else ("Microsoft YaHei UI","normal")
                pt = round(points*size/196)
                probe = tkfont.Font(root=canvas,family=family,size=pt,weight=weight)
                while pt>7 and probe.measure(value)>76*scale:
                    pt -= 1
                    probe.configure(size=pt)
                canvas.itemconfigure(item,text=value,fill=color,font=(family,pt,weight))
        previous = bands

    canvas.update_reading = update
    app.bind_reading(update)
    return canvas


def _label(parent, app, text="", size=9, color=None, bold=False, numeric=False, **kw):
    family = "Segoe UI" if numeric or app.prefs.get("language")=="en" else "Microsoft YaHei UI"
    return tk.Label(parent,text=text,bg=parent["bg"],fg=color or app.text,bd=0,padx=0,pady=0,
                    font=(family,size,"bold" if bold else "normal"),**kw)


def _round(parent,app,fill,radius,border=None):
    canvas = tk.Canvas(parent,width=1,height=1,highlightthickness=0,bd=0,bg=parent["bg"])
    def draw(event):
        w,h = event.width,event.height
        r = min(app.s(radius),w/2,h/2)
        canvas.delete("plate")
        canvas.create_polygon(r,1,w-r,1,w-1,1,w-1,r,w-1,h-r,w-1,h-1,w-r,h-1,
                              r,h-1,1,h-1,1,h-r,1,r,1,1,smooth=True,fill=fill,
                              outline=border or fill,tags="plate")
    canvas.bind("<Configure>",draw)
    return canvas


def _button(parent,app,text,command,primary=False,header=False):
    base = app.lav if primary else parent["bg"] if header else app.elevated
    fg = ("#FFFFFF" if app.prefs["theme"] == "light" else "#0E1117") if primary else app.text
    hover = base if primary else app.hover
    pressed = base if primary else app.active
    border = base if primary or header else app.soft_border
    box = _round(parent,app,base,6,border)
    family = "Segoe UI" if app.prefs.get("language")=="en" else "Microsoft YaHei UI"
    control = tk.Button(box,text=text,command=command,font=(family,9,"normal" if header else "bold"),
                        bg=base,fg=fg,activebackground=pressed,activeforeground=fg,
                        disabledforeground=app.muted,relief="flat",bd=0,highlightthickness=0,
                        padx=0,pady=0,cursor="hand2",takefocus=True)
    control.pack(fill="both",expand=True,padx=app.s(4),pady=app.s(4))
    def shade(color):
        box.itemconfigure("plate",fill=color)
        control.configure(bg=color)
    control.bind("<Enter>",lambda _:shade(hover))
    control.bind("<Leave>",lambda _:shade(base))
    control.bind("<ButtonPress-1>",lambda _:shade(pressed))
    control.bind("<ButtonRelease-1>",lambda _:shade(hover))
    control.bind("<FocusIn>",lambda _:box.itemconfigure("plate",outline=app.lav,width=app.s(2)))
    control.bind("<FocusOut>",lambda _:box.itemconfigure("plate",outline=border,width=1))
    control.bind("<Return>",lambda _:control.invoke())
    box.configure(cursor="hand2")
    box.bind("<ButtonRelease-1>",lambda _:control.invoke())
    return control


def _pace(app, key, seconds, now):
    if unlimited(app,key):
        return "∞"
    value = app.data.get(key)
    remaining = _time_percent(app.data.get(key + "_reset"), seconds, now)
    return "—" if value is None or remaining is None else f"{value - remaining:+.1f}pp"


@dataclass(frozen=True)
class Insight:
    text: str
    pace: float | None = None
    daily: float | None = None
    risk: str = ""
    report: backtest.Result = backtest.Result()


def insight(app, key, now):
    """One forecast for the drawer, overview and detailed analysis."""
    tr = app.tr
    if unlimited(app,key):
        return Insight(tr("无周上限","No weekly cap") if app.data.get("weekly_unlimited")
                       else tr("无周上限（手动）","No weekly cap (manual)"))
    reset = app.data.get(key+"_reset")
    remaining = app.data.get(key)
    if key == "five_hour" and remaining is None and app.data.get("weekly") is not None:
        return Insight(tr("未提供 5 小时额度", "5h quota unavailable"))
    if remaining is None or not reset or reset <= now:
        return Insight(tr("等待有效额度", "Awaiting quota"))
    cycle = 300 if key == "five_hour" else 10080
    daily = remaining / max(1, (reset-now)/86400) if key == "weekly" else None
    points = app.history.get(cycle, [])
    # Never use later observations for either the model choice or its inputs.
    end = bisect_right(points, now, key=lambda p:p[0])
    report = backtest.evaluate(points[:end])
    if remaining == 0:
        return Insight(tr("额度已用尽","Quota exhausted"), daily=daily, report=report)
    start = bisect_left(points, now-forecast.LOOKBACK, 0, end, key=lambda p:p[0])
    recent = points[start:end]
    if recent and recent[-1][1][0] != remaining:
        return Insight(tr("等待最新采样","Awaiting fresh sample"), daily=daily, report=report)
    result = forecast.projection(recent, now, reset=reset, model=report.model)
    if report.model == "robust" and result.speed is None:
        # A historical winner can lack enough active blocks in the new cycle.
        report = replace(report, model="baseline")
        result = forecast.projection(recent, now, reset=reset)
    pace = result.speed * 3600 if result.speed is not None else None
    risk = ""
    if result.exhaustion and now < result.exhaustion < reset:
        when = datetime.fromtimestamp(result.exhaustion).strftime("%m-%d %H:%M")
        risk = tr(f"可能于 {when} 提前用尽", f"May run out by {when}")
    return Insight(result.text(tr), pace, daily, risk, report)


def estimate(app, key, now):
    return insight(app,key,now).text


def status_badge(parent, app, text, ink, canvas=None):
    from tkinter.font import Font
    font = Font(root=parent, family="Segoe UI" if app.prefs.get("language")=="en" else "Microsoft YaHei UI",
                size=9,weight="bold")
    h = max(app.s(22),font.metrics("linespace")+app.s(3))
    w = font.measure(text)+app.s(31)
    if canvas is None:
        canvas = tk.Canvas(parent,width=w,height=h,bg=parent["bg"],highlightthickness=0)
    else:
        canvas.delete("all")
        canvas.configure(width=w,height=h)
    canvas.badge = text,ink
    canvas.font = font
    bg = "#"+"".join(f"{round((base*.88+accent*.12)/257):02x}" for base,accent in
                     zip(canvas.winfo_rgb(parent["bg"]),canvas.winfo_rgb(ink)))
    for x in (0,w-h):
        canvas.create_oval(x,0,x+h,h,outline="",fill=bg)
    canvas.create_rectangle(h/2,0,w-h/2,h,outline="",fill=bg)
    r = app.s(3)
    canvas.create_oval(h/2-r,h/2-r,h/2+r,h/2+r,fill=ink,outline="")
    canvas.create_text(app.s(21),h/2,text=text,anchor="w",font=font,fill=ink)
    return canvas


def _status(app):
    tr = app.tr
    waiting = sum(task["status"] == "interaction" for task in app.tasks)
    working = sum(task["status"] == "working" for task in app.tasks)
    if app.approval_pending:
        status, color = tr("等待授权", "Approval"), app.gold
    elif waiting:
        status, color = tr(f"待确认 {waiting}", f"Waiting {waiting}"), app.gold
    elif not app.connected:
        state = getattr(app, "monitor", None)
        if state == "checking":
            status, color = tr("连接中", "Connecting"), app.muted
        elif state == "no_host":
            status, color = tr("等待 Codex", "No Codex"), app.muted
        else:
            status, color = tr("任务暂停", "No signal"), app.rose
    elif working:
        status, color = tr(f"运行中 · {working}", f"Running · {working}"), app.mint
    else:
        status, color = tr("空闲", "Idle"), app.muted

    return status,color,waiting


def _insights(parent,app,now):
    from type_b import drawer
    app.drawer_parent=parent
    drawer.render(parent,app,now)


def _card(parent,app,padx,pady,border=None):
    plate = _round(parent,app,app.elevated,8,border)
    inner = tk.Frame(plate,bg=app.elevated)
    inner.pack(fill="both",expand=True,padx=app.s(padx),pady=app.s(pady))
    return inner


def _cycle_card(parent,app,period,title,accent):
    key,seconds = period
    tr,s = app.tr,app.s
    row = tk.Frame(parent,bg=parent["bg"])
    row.pack(fill="x",pady=s(7))
    top = tk.Frame(row,bg=row["bg"])
    top.pack(fill="x")
    value = _label(top,app,size=15,color=accent,bold=True,numeric=True)
    value.pack(side="right")
    _label(top,app,title,9,bold=True).pack(side="left")
    level=track(row,app,accent,7)
    level.pack(fill="x",pady=(s(3),s(4)))
    meta = _label(row,app,size=9,color=app.muted)
    meta.pack(anchor="w",pady=(s(3),0))
    timing = _label(row,app,size=9,color=app.muted)
    timing.pack(anchor="w",pady=(s(2),0))

    def update(now):
        remaining = app.data.get(key)
        reset = app.data.get(key+"_reset")
        if unlimited(app,key):
            level.update_level(None)
            value.configure(text="∞",fg=accent)
            meta.configure(text=estimate(app,key,now))
            timing.configure(text=tr("无需重置","No reset"))
            return
        if reset and reset<=now:
            remaining = None
        level.update_level(remaining)
        if key == "five_hour" and remaining is None and app.data.get("weekly") is not None:
            value.configure(text="—", fg=app.muted)
            meta.configure(text=tr("未提供 5 小时额度", "5h quota unavailable"))
            timing.configure(text="")
            return
        value.configure(text=_percent(remaining),fg=app.muted if remaining is None else
                        app.rose if remaining<=10 else accent)
        used = _percent(None if remaining is None else round(100-remaining,2))
        pace=_pace(app,key,seconds,now) if remaining is not None else "—"
        meta.configure(text=tr(f"已用 {used}  ·  {pace}",f"Used {used}  ·  {pace}"))
        when = "—"
        if reset and reset>now:
            hours,mins = divmod(math.ceil((reset-now)/60),60)
            days,hours = divmod(hours,24)
            span = f"{days}d {hours}h" if days else f"{hours}h {mins}m"
            stamp = datetime.fromtimestamp(reset).strftime("%m-%d %H:%M" if key=="weekly" else "%H:%M")
            when = f"{span} ({stamp})"
        timing.configure(text=tr("重置 ","Reset ")+when)
    app.bind_reading(update)


def _daily_line(parent,app):
    tr,s=app.tr,app.s
    card=_card(parent,app,14,11,app.soft_border)
    card.master.pack(fill="x",pady=(0,s(6)))
    line=tk.Frame(card,bg=card["bg"])
    line.pack(fill="x")
    _label(line,app,tr("今日可用","Available today"),10,bold=True).pack(side="left")
    amount=_label(line,app,color=app.gold,bold=True,size=12)
    amount.pack(side="right")
    level=track(card,app,app.gold,8)
    level.pack(fill="x",pady=s(8))
    meta=_label(card,app,color=app.muted)
    meta.pack(anchor="w")
    for widget in (card,line,amount,level,meta,*line.winfo_children()):
        widget.configure(cursor="hand2")
        widget.bind("<ButtonRelease-1>",lambda e:app.go("analytics"))
    def update(now):
        plan=budget.daily(app.data,app.prefs,now)
        if plan:
            left=max(0,app.data['weekly']-plan.target)
            amount.configure(text=tr(f"{left:.1f} 个百分点",f"{left:.1f} pp"),fg=app.gold)
            level.update_level(min(100,100*left/plan.amount) if plan.amount else None)
            meta.configure(text=tr(f"日预算 {plan.amount:g} 个百分点    ·    留存 {plan.target:g}%    ·    调整提醒 ↗",
                                f"Budget {plan.amount:g} pp   ·   Keep {plan.target:g}%   ·   Edit alert ↗"))
        else:
            amount.configure(text="—",fg=app.muted)
            meta.configure(text=tr("暂无有效周预算","No weekly budget available"))
            level.update_level(None)
    app.bind_reading(update)


def _credits(parent,app):
    s,tr = app.s,app.tr
    card = tk.Frame(parent,bg=app.surface)
    card.pack(fill="x",pady=(s(10),s(10)))
    card.columnconfigure(1,weight=1)
    _label(card,app,tr("可用重置卡 · 只读","Reset credits · Read only"),color=app.muted).grid(row=0,column=0,sticky="w")
    _label(card,app,tr("到期时间","Expiry"),color=app.muted).grid(row=1,column=0,sticky="w",pady=s(6))
    count = _label(card,app,color=app.gold,bold=True,numeric=True)
    count.grid(row=0,column=1,sticky="e")
    expire = _label(card,app,numeric=True,bold=True)
    expire.grid(row=1,column=1,sticky="e")
    details = _label(card,app,color=app.muted,numeric=True,justify="left",wraplength=s(318))
    opened = False

    def toggle():
        nonlocal opened
        opened = not opened
        if opened:
            details.grid(row=3,column=0,columnspan=2,sticky="w",pady=(s(5),0))
        else:
            details.grid_remove()
        more.configure(text=caption())
        app.redraw()

    def caption():
        return tr("收起明细 ▴","Hide details ▴") if opened else tr("查看全部到期明细 ▾","All expiry details ▾")

    more = _button(card,app,caption(),toggle,header=True)
    more.configure(fg=app.lav)
    more.master.grid(row=2,column=0,columnspan=2,sticky="w")
    def update(now):
        total = app.data.get("credits")
        dates = sorted(d for d in app.data.get("expires") or [] if d>now)
        count.configure(text="—" if total is None else tr(f"{total:g} 张",f"{total:g}"))
        summary = " / ".join(map(_stamp,dates[:2])) or (tr("暂无到期时间","Expiry unavailable") if total else "—")
        expire.configure(text=summary+(" …" if len(dates)>2 else ""))
        details.configure(text="  ·  ".join(map(_stamp,dates)) or tr("暂无到期时间","Expiry unavailable"))
    app.bind_reading(update)


def render(outer,app):
    now = time.time()
    s,tr = app.s,app.tr
    parent = tk.Frame(outer,bg=app.surface,padx=s(16),pady=s(12))
    outer.rowconfigure(0,minsize=s(588))
    outer.columnconfigure(1,weight=1)
    parent.grid(row=0,column=1,sticky="nsew")
    if app.extra:
        outer.columnconfigure(0,minsize=app.extra)
        tk.Frame(outer,width=1,bg=app.soft_border).grid(row=0,column=0,sticky="nse")
        side = tk.Frame(outer,bg=app.bg)
        side.grid(row=0,column=0,sticky="nsew",padx=(0,1))
        _insights(side,app,now)

    header = tk.Frame(parent,bg=app.surface)
    header.pack(fill="x",pady=(s(2),s(12)))
    identity_mark(header,app).pack(side="left",padx=(0,s(5)))
    _label(header,app,"Quota Pulse",11,bold=True,numeric=True).pack(side="left")
    status,color,waiting = _status(app)
    badge = status_badge(header,app,status,color)
    badge.pack(side="left",padx=s(3))
    settings = _button(header,app,"⚙",lambda:app.go("settings"),header=True)
    settings.configure(font=("Segoe UI Symbol",12))
    settings.master.pack(side="right")
    app.expand_button = _button(header,app,tr("收起","Compact") if app.expanded else tr("展开","Expand"),
                                app.toggle_expand,header=True)
    app.expand_button.configure(width=7 if app.prefs.get("language")=="en" else 4)
    app.expand_button.master.pack(side="right",padx=s(3))
    refresh = _button(header,app,"",app.refresh,header=True)
    refresh.master.pack(side="right")

    line=tk.Frame(parent,bg=app.surface)
    line.pack(fill="x",pady=(s(4),0))
    _label(line,app,tr("剩余额度","Quota remaining"),size=12,bold=True).pack(side="left")
    plan=_label(line,app,color=app.muted,numeric=True)
    plan.pack(side="right")
    app.bind_reading(lambda _:plan.configure(text="ChatGPT  /  "+(app.data.get("plan_type") or "—").capitalize()))
    hero = tk.Frame(parent,bg=app.surface)
    hero.pack(fill="x",pady=(s(4),s(12)))
    orbit(hero,app,152,hero=True).pack(side="left",padx=(0,s(17)))
    rows = tk.Frame(hero,bg=hero["bg"])
    rows.pack(side="left",fill="x",expand=True)
    if not week_only(app.data):
        _cycle_card(rows,app,PERIODS[0],tr("5 小时剩余","5h remaining"),app.mint)
        tk.Frame(rows,bg=app.border,height=1).pack(fill="x")
    _cycle_card(rows,app,PERIODS[1],tr("每周剩余","Weekly left"),app.lav)
    if week_only(app.data):
        plan_text=_label(rows,app,color=app.muted,wraplength=s(182),justify="left")
        plan_text.pack(anchor="w",pady=(0,s(6)))
        app.bind_reading(lambda at:plan_text.configure(text=estimate(app,"weekly",at)))
    _daily_line(parent,app)
    context = _button(parent,app,"",lambda:app.go("tasks"))
    context.master.pack(fill="x",pady=s(3))
    def update_context(_):
        rows = context_usage.ranked(getattr(app,"contexts",{}),app.prefs)
        count = sum(r["near"] for r in rows.values())
        label = tr("暂无本机读数","No readings") if not rows else tr("暂无临近压缩","All clear")
        if count:
            ident, row = next(iter(rows.items()))
            usage,margin=context_usage.details(row,app.prefs.get("language")=="en")
            label = f'{row["title"][:14]} · {row["left"]}%\n{usage}\n{margin}'
            context.configure(command=lambda:app.jump(ident))
        else:
            context.configure(command=lambda:app.go("tasks"))
        context.configure(text=tr("上下文 · ","Context · ")+label+" ↗")
    app.bind_reading(update_context)
    _credits(parent,app)

    actions = tk.Frame(parent,bg=app.surface)
    actions.pack(fill="x",pady=(s(6),0))
    if not app.extra:
        stacked = tk.Frame(parent,bg=app.elevated)
        app.stacked_drawer = stacked
        back = _button(stacked,app,tr("收起分析 ↑","Collapse trends ↑"),app.toggle_expand)
        back.master.pack(anchor="e",padx=s(8),pady=(s(4),0))
        charts=tk.Frame(stacked,bg=app.surface,height=s(558))
        charts.pack(fill="x")
        charts.pack_propagate(False)
        _insights(charts,app,now)
        def stack(now):
            if app.expanded and not stacked.winfo_manager():
                stacked.pack(fill="x",before=actions,pady=(0,s(10)))
            elif not app.expanded:
                stacked.pack_forget()
        app.bind_reading(stack)
    for index,(label,page) in enumerate(((tr("总览","Overview"),"overview"),(tr("任务中心","Tasks"),"tasks"),
                                         (tr("详细分析 ↗","Analytics ↗"),"analytics"))):
        actions.columnconfigure(index,weight=5 if index==2 else 4,uniform="nav")
        actions.rowconfigure(0,minsize=s(34))
        button = _button(actions,app,label,lambda target=page:app.go(target),primary=index==2)
        button.master.grid(row=0,column=index,sticky="nsew",padx=s(3) if index==1 else 0)
        if page=="tasks":
            tasks_button = button

    footer = _label(parent,app,size=9,color=app.subtle)
    footer.pack(side="bottom",anchor="w",pady=(s(12),0))
    sources = {"live":tr("实时","Live"),"cache":tr("缓存","Cache"),"local":tr("本地","Local")}
    def update(now):
        data = app.data
        status,color,waiting = _status(app)
        if badge.badge!=(status,color):
            status_badge(header,app,status,color,badge)
        tasks_button.configure(text=tr("任务中心","Tasks")+(f" · {waiting}" if waiting else ""))
        refresh.configure(text=tr("刷新中","…") if app.busy else tr("刷新额度","Refresh quota"),
                          state=tk.DISABLED if app.busy else tk.NORMAL)
        source = sources.get(data.get("source"),tr("暂无数据","No data"))
        stamp = _stamp(data.get("observed"))
        line = tr(f"账号额度 · {source} · {stamp}",f"Account quota · {source} · {stamp}")
        if data.get("error"):
            line += tr(" · 刷新失败"," · Refresh failed")
        footer.configure(text=line,fg=app.rose if data.get("error") else app.subtle)
    app.bind_reading(update)
