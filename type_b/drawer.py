"""Measured quota history in the quick panel's expandable column."""
import tkinter as tk
from tkinter import font

from type_b import analytics, forecast, quick


def _series(history, start, end):
    """Keep isolated measurements and split at gaps and cycle boundaries."""
    runs, markers, previous = [], set(), None
    for stamp, (value, deadline) in sorted(history, key=lambda p: p[0]):
        if not start <= stamp <= end:
            continue
        if value is None or not 0 <= value <= 100:
            previous = None
            continue
        point = (stamp, value, deadline)
        marker = analytics._reset_between(previous, point) if previous else None
        if marker is not None:
            markers.add(marker)
        if (previous is None or marker is not None or
                stamp-previous[0] > forecast.MAX_GAP or
                (not forecast.same_deadline(previous[2], deadline)
                 and not forecast.rolling_deadline(previous, point))):
            runs.append([])
        else:
            runs[-1].append((stamp, previous[1]))
        runs[-1].append((stamp, value))
        previous = point
    return runs, markers


def _round(canvas, box, radius, fill, border):
    x, y, right, bottom = box
    r = radius
    canvas.create_polygon(x+r,y, right-r,y, right,y, right,y+r,
                          right,bottom-r, right,bottom, right-r,bottom,
                          x+r,bottom, x,bottom, x,bottom-r, x,y+r, x,y,
                          smooth=True, fill=fill, outline=border)


def _card(parent, app, now, key, cycle, color, title, ago):
    s, tr = app.s, app.tr
    canvas = tk.Canvas(parent, width=1, height=s(224), bg=parent["bg"], bd=0,
                       highlightthickness=0)
    canvas.pack(fill="x", pady=(s(12),0))
    small = font.Font(root=canvas, family="Microsoft YaHei UI", size=8)
    bold = font.Font(root=canvas, family="Segoe UI", size=9, weight="bold")
    last = None

    def paint():
        nonlocal last
        w = canvas.winfo_width()
        if w < s(160):
            return
        uncapped = quick.unlimited(app,key)
        history = () if uncapped else tuple(app.history.get(cycle, ()))
        verdict = quick.estimate(app,key,now)
        signature = (w, history, verdict, uncapped, int(now//60))
        if last == signature:
            return
        last = signature
        canvas.delete("all")
        border = getattr(app,"soft_border",app.border)
        _round(canvas,(1,1,w-1,s(224)-1),s(8),app.elevated,border)
        left, right = s(12), w-s(12)

        def text(x,y,label,anchor="w",ink=app.muted,face=small):
            canvas.create_text(x,s(y),text=label,fill=ink,font=face,anchor=anchor)

        canvas.create_oval(left,s(14),left+s(8),s(22),fill=color,outline="")
        text(left+s(14),18,title,ink=app.text,face=bold)
        text(left,41,verdict,ink=color,face=bold)
        _round(canvas,(left,s(59),right,s(177)),s(6),app.surface,border)
        duration = cycle*60
        start = now-duration
        runs, markers = _series(history,start,now)
        if not runs:
            message = "∞" if uncapped else tr("暂无历史采样","No history samples")
            text(w/2,118,message,"center")
            return

        def x(stamp):
            return left+s(9)+(stamp-start)/duration*(right-left-s(18))

        def y(value):
            return s(68)+(1-value/100)*s(100)

        points = analytics._history(history,start,now)
        for a,b,deadline in analytics._reference_periods(points,start,now,duration):
            if b>a:
                canvas.create_line(x(a),y(100*(deadline-a)/duration),
                                   x(b),y(100*(deadline-b)/duration),
                                   fill=app.subtle,dash=(s(4),s(3)))
        for stamp in markers:
            canvas.create_line(x(stamp),y(100),x(stamp),y(0),fill=app.gold,width=s(1))
        for run in runs:
            if len(run)>1:
                canvas.create_line([(x(t),y(v)) for t,v in run],fill=color,
                                   width=s(2),joinstyle="round")
            px,py = x(run[-1][0]),y(run[-1][1])
            r = s(2)
            canvas.create_oval(px-r,py-r,px+r,py+r,fill=color,outline="")
        text(left,199,ago)
        text(right,199,tr("现在","Now"),"e")
        legend = (tr("金线重置 · 虚线匀速","Gold reset · Dash pace") if cycle==300
                  else tr("缺口留白不连线","Gaps left blank"))
        if small.measure(legend)+2*small.measure(ago)+s(12)<right-left:
            text(w/2,199,legend,"center")

    def update(stamp):
        nonlocal now
        now = stamp
        paint()

    canvas.bind("<Configure>",lambda _:paint())
    app.bind_reading(update)


def render(parent,app,now):
    s,tr = app.s,app.tr
    body = tk.Frame(parent,bg=app.surface,padx=s(16),pady=s(16))
    body.pack(fill="both",expand=True)
    head = tk.Frame(body,bg=app.surface)
    head.pack(fill="x")
    tk.Label(head,text=tr("可用时长估算与趋势","Runway & trends"),bg=app.surface,
             fg=app.text,font=("Microsoft YaHei UI",10,"bold")).pack(side="left")
    tk.Label(head,text=tr("实测采样 · 不补线","Measured only"),bg=app.surface,
             fg=app.muted,font=("Microsoft YaHei UI",8)).pack(side="right")
    if not quick.week_only(app.data):
        _card(body,app,now,"five_hour",300,app.mint,tr("5 小时窗（近 5 小时）","5-hour window · Last 5h"),tr("5 小时前","5h ago"))
    _card(body,app,now,"weekly",10080,app.lav,tr("周额度窗（近 7 天）","Weekly window · Last 7d"),tr("7 天前","7d ago"))
    if quick.week_only(app.data):
        tk.Label(body,text=tr("当前仅返回周额度","Weekly quota only"),fg=app.lav,bg=app.surface,
                 font=("Microsoft YaHei UI",10,"bold")).pack(anchor="w",pady=(s(20),s(5)))
        tk.Label(body,text=tr("紫线为剩余额度，虚线为匀速参考。金色竖线标记重置，空白表示缺少采样。",
                              "Purple shows the balance. Dashes show reference pace. Gold marks resets. Gaps mean no samples."),
                 justify="left",wraplength=s(295),fg=app.muted,bg=app.surface,
                 font=("Microsoft YaHei UI",9)).pack(anchor="w")
    tk.Label(body,text=tr("仅基于已记录采样，刷新失败时保留缓存曲线。",
                          "Recorded samples only. Cached trends stay visible if refresh fails."),
             fg=app.muted,bg=app.surface,justify="left",anchor="w",wraplength=s(308),
             font=("Microsoft YaHei UI",8)).pack(side="bottom",fill="x",pady=(s(9),0))
