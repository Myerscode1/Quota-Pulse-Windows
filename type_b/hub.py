"""Hub navigation and quota overview."""
from datetime import datetime
import time
import tkinter as tk

from type_b import quick


def navigation(parent, app, tabs):
    s = app.s
    rail = tk.Frame(parent, bg=app.surface, width=s(176))
    rail.pack(side="left", fill="y")
    rail.pack_propagate(False)
    tk.Frame(parent, bg=app.border, width=1).pack(side="left", fill="y")
    heading = tk.Frame(rail,bg=app.surface)
    heading.pack(fill="x",padx=s(14),pady=(s(14),s(5)))
    controls=[]
    def layout():
        compact=getattr(app,"rail_compact",False)
        rail.configure(width=s(62 if compact else 176))
        section.configure(text="" if compact else app.tr("偏好","PREFERENCES"))
        if compact:
            title.pack_forget()
        else:
            title.pack(side="left",padx=s(8))
        for icon,button in controls:
            if compact:
                icon.pack_forget()
                button.configure(text=icon["text"],font=("Segoe MDL2 Assets",11),anchor="center")
            else:
                icon.pack(side="left",padx=(s(10),s(6)),before=button)
                button.configure(text=button.caption,anchor="w")
            styles[button.page]()
    def toggle():
        app.rail_compact=not getattr(app,"rail_compact",False)
        layout()
    tk.Button(heading,text="\ue700",font=("Segoe MDL2 Assets",11),relief="flat",cursor="hand2",
              bd=0,bg=app.surface,fg=app.muted,activebackground=app.elevated,
              activeforeground=app.lav,padx=s(8),pady=s(7),command=toggle).pack(side="left")
    title=tk.Label(heading,text=app.tr("工作区","WORKSPACE"),font=("Microsoft YaHei UI",9,"bold"),
                   bg=app.surface,fg=app.subtle)
    items = {**tabs, "quick": ("快捷面板", "Quick panel")}
    icons = dict(overview="\ue80f", tasks="\ue8fd", analytics="\ue9d2",
                 companion="\ueb51", settings="\ue713", quick="\ue8a7")
    styles = {}
    for page, names in items.items():
        current = page == app.page
        color = app.lav if current else app.muted
        active = "#2B2942" if app.prefs["theme"] == "dark" else "#ECE9FF"
        bg = active if current else app.surface
        if page=="companion":
            tk.Frame(rail,bg=app.border,height=1).pack(fill="x",padx=s(18),pady=s(15))
            section=tk.Label(rail,bg=app.surface,fg=app.subtle,font=("Microsoft YaHei UI",9,"bold"))
            section.pack(anchor="w",padx=s(22),pady=(0,s(6)))
        row = tk.Frame(rail, bg=bg, cursor="hand2")
        row.pack(fill="x", side="bottom" if page == "quick" else "top",
                 padx=s(9), pady=(s(3), s(14) if page == "quick" else 0))
        stripe = tk.Frame(row, width=s(3), bg=color if current else bg)
        stripe.pack(side="left", fill="y", pady=s(10))
        icon = tk.Label(row, text=icons[page], font=("Segoe MDL2 Assets", 11), bg=bg, fg=color)
        icon.pack(side="left", padx=(s(10),s(6)))
        button = tk.Button(row, text=app.tr(*names), font=("Microsoft YaHei UI",10,"bold" if current else "normal"),
                           bg=bg, fg=color if current else app.text, relief="flat", bd=0,
                           activebackground=app.border, activeforeground=app.text, anchor="w",
                           pady=s(10), padx=0, command=lambda name=page: app.go(name))
        button.pack(side="left", fill="x", expand=True)
        button.page,button.caption=page,app.tr(*names)
        controls.append((icon,button))
        for widget in (row, stripe, icon):
            widget.bind("<ButtonRelease-1>", lambda _, b=button: b.invoke())
        def style(hover=False, name=page, widgets=(row,stripe,icon,button)):
            panel, marker, symbol, label = widgets
            selected = name == app.page
            background = app.elevated if hover else app.surface
            if selected:
                background = active
            for widget in (panel, symbol, label):
                widget.configure(bg=background)
            marker.configure(bg=app.lav if selected or hover else background)
            symbol.configure(fg=app.lav if selected else app.muted)
            label.configure(fg=app.lav if selected or hover else app.text,
                            font=("Segoe MDL2 Assets",11) if getattr(app,"rail_compact",False)
                            else ("Microsoft YaHei UI",10,"bold" if selected else "normal"))

        styles[page] = style
        for widget in (row, stripe, icon, button):
            widget.bind("<Enter>", lambda _, change=style: change(True))
            widget.bind("<Leave>", lambda _, change=style: change(False))
    layout()
    return styles


def overview(parent, app):
    tr, s = app.tr, app.s
    card = tk.Frame(parent, bg=app.surface, padx=s(16), pady=s(12),
                    highlightbackground=app.border, highlightthickness=1)
    card.pack(fill="x", pady=(0,s(15)))
    gauge = tk.Frame(card, bg=app.surface)
    gauge.pack(side="left", padx=(0,s(14)))
    quick.orbit(gauge, app, 204).pack()
    stamp_label = app.label(gauge,"",9,app.muted,anchor="center")
    rows = {}
    info = tk.Frame(card,bg=app.surface)
    info.pack(side="left", fill="x", expand=True, padx=s(6))
    plan = tk.Frame(info,bg=app.surface)
    plan.pack(fill="x",pady=(0,s(5)))
    plan_title=app.label(plan,"",11,app.text,True,side="left")
    app.button(plan,tr("详细分析 ↗","Analytics ↗"),lambda:app.go("analytics"),side="right")
    for key, title, color in (("five_hour",tr("5 小时剩余","5 hours left"),app.mint),
                              ("weekly",tr("本周剩余","Weekly remaining"),app.lav)):
        if key=="five_hour" and quick.week_only(app.data):
            continue
        head = tk.Frame(info,bg=app.surface)
        head.pack(fill="x",pady=(s(6),0))
        app.label(head,title,10,app.text,True,side="left")
        number = tk.Label(head,bg=app.surface,fg=color,font=("Segoe UI",16,"bold"))
        number.pack(side="right")
        track = tk.Frame(info,bg=app.border,height=s(5))
        track.pack(fill="x",pady=s(3))
        rows[key] = (number, tk.Frame(track,bg=color), app.label(info,"",9,app.muted),
                     app.label(info,"",9,app.muted))
    tk.Frame(info,bg=app.border,height=1).pack(fill="x",pady=s(10))
    credit_label = app.label(info,"",10,app.gold)

    def update(now):
        data = app.data
        plan_title.configure(text="ChatGPT  /  "+((data.get("plan_type") or "").capitalize()
                              or tr("额度概览","Quota")))
        observed = data.get("observed")
        stamp = datetime.fromtimestamp(observed).strftime("%H:%M") if observed else "—"
        source = {"live":tr("实时", "Live"), "cache":tr("缓存","Cache"),
                  "local":tr("本地","Local")}.get(data["source"], tr("等待数据","No data"))
        stamp_label.configure(text=(tr("刷新失败","Refresh failed") if data["error"] else source)+"  ·  "+stamp,
                  fg=app.rose if data["error"] else app.muted)
        for key,(number,bar,description,prediction) in rows.items():
            outlook = quick.insight(app,key,now)
            value, reset = data[key], data[key+"_reset"]
            if reset and reset <= now:
                value = None
            number.configure(text="∞" if quick.unlimited(app,key) else quick._percent(value))
            bar.place(relwidth=(value or 0)/100,relheight=1)
            detail = tr("无需重置","No reset") if quick.unlimited(app,key) else tr("重置时间待更新","Reset unavailable")
            if reset and value is not None:
                detail = tr("重置于 ","Resets ")+datetime.fromtimestamp(reset).strftime("%m-%d %H:%M")
                if outlook.daily is not None:
                    daily = outlook.daily
                    detail += tr(f"   ·   日均可用 {daily:.1f}%",f"   ·   {daily:.1f}% daily budget")
            description.configure(text=detail)
            prediction.configure(text=tr("估算 · ","Est. · ")+outlook.text,
                                 fg=app.gold if outlook.risk else app.muted)
        credits = data["credits"]
        line = tr("重置机会   ","Reset credits   ")+("—" if credits is None else str(credits))
        expiry = min((date for date in data["expires"] if date>now), default=None)
        if expiry:
            line += tr("   ·   最早到期 ","   ·   First expiry ")+datetime.fromtimestamp(expiry).strftime("%m-%d %H:%M")
        elif credits:
            line += tr("   ·   暂无到期时间", "   ·   Expiry unavailable")
        credit_label.configure(text=line)
    app.bind_reading(update)
