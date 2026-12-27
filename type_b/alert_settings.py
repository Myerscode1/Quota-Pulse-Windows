"""Local soft-alert controls and a live preview of the two hands."""
import time
import tkinter as tk

from type_b import budget, quick


def availability(app):
    now = time.time()
    plan = budget.daily(app.data, app.prefs, now)
    short = app.data.get("five_hour_reset")
    return (app.data.get("scope"), plan and plan.key,
            bool(budget.percent(app.data.get("five_hour")) and short and short > now))


def render(parent, app):
    tr, s = app.tr, app.s
    options = app.prefs.copy()
    plan = budget.daily(app.data, options, time.time())
    app.alert_windows = availability(app)
    card = tk.Frame(parent, bg=app.surface, padx=s(14), pady=s(12))
    card.pack(fill="x", pady=1)
    gauge = quick.orbit(card, app, 170, options=options)
    gauge.pack(side="left", padx=(0,s(16)))
    controls = tk.Frame(card, bg=app.surface)
    controls.pack(side="left", fill="x", expand=True)

    def update_budget(amount):
        options["daily_amounts"] = budget.overrides(options, plan, amount)
        gauge.update_reading(time.time())

    def save_budget(amount):
        if app.alert_windows != availability(app):
            app.redraw()
            return
        app.save(daily_amounts=budget.overrides(app.prefs, plan, amount))

    def row(key, title, color, value, maximum, daily=False):
        head = tk.Frame(controls, bg=app.surface)
        head.pack(fill="x")
        enabled = tk.BooleanVar(master=head, value=options[key])
        switch = tk.Checkbutton(head, text=title, variable=enabled, font=("Microsoft YaHei UI",10,"bold"),
                                bg=app.surface, fg=app.text, selectcolor=app.elevated,
                                activebackground=app.surface, activeforeground=color, bd=0,
                                highlightthickness=0, cursor="hand2",
                                command=lambda:app.save(**{key:enabled.get()}))
        switch.pack(side="left")
        if value is None:
            app.label(head,tr("暂无可用额度数据","No reading yet"),9,app.muted,side="right")
            return
        if daily:
            app.button(head, tr("自动","Auto"), lambda:save_budget(None),
                       active=not plan.manual, side="right", padx=(s(8),0))
        label = app.label(head,"",10,color,True,side="right")
        state = tk.DoubleVar(master=head, value=value)
        def refresh(*_):
            v = state.get()
            if daily:
                target = max(0,round(plan.opening-v,4))
                label.configure(text=tr(f"用 {v:g}%  ·  留 {target:g}%",f"Use {v:g}%  ·  Keep {target:g}%"))
                update_budget(v)
            else:
                label.configure(text=tr(f"剩余低于 {v:g}%", f"Below {v:g}%"))
        def commit(_):
            if state.get() != value:
                if daily:
                    save_budget(state.get())
                else:
                    app.save(short_limit=int(state.get()))
        slider = tk.Scale(controls, orient="horizontal", showvalue=False, variable=state,
                          from_=min(.1,maximum) if daily else 1, to=maximum,
                          resolution=.1 if daily else 1, bg=color, activebackground=color,
                          troughcolor=app.border, width=s(6), sliderlength=s(15),
                          highlightthickness=0, bd=0, sliderrelief="flat", cursor="hand2",
                          state="normal" if enabled.get() else "disabled")
        slider.pack(fill="x", pady=(s(5),s(7)))
        trace = state.trace_add("write", refresh)
        slider.bind("<Destroy>", lambda _:state.trace_remove("write",trace))
        slider.bind("<ButtonRelease-1>", commit)
        slider.bind("<KeyRelease>", commit)
        refresh()

    row("daily_notice", tr("今日预算","Today's weekly budget"), app.lav,
        plan.amount if plan else None, plan.opening if plan else None, True)
    if plan and options["daily_notice"]:
        hint = tr(f"外针指向今日保留量  ·  日初 {plan.opening:g}%  /  {plan.days} 天，调整仅今天有效",
                  f"Outer hand · reserve from {plan.opening:g}% over {plan.days} days. Edits last today.")
    else:
        hint = tr("无日预算时，外针显示本周已过时间","Without a budget the outer hand shows elapsed time.")
    app.label(controls,hint,9,app.muted,anchor="w",pady=(0,s(10)))
    row("short_notice",tr("5 小时提醒","5-hour alert"),app.mint,
        budget.short_limit(options) if app.alert_windows[2] else None,100)
    app.label(controls,tr("内针显示 5 小时窗口已过时间","Inner hand · elapsed time in the 5-hour window"),9,app.muted)
    hint = (tr("已静音，指针仍会更新","Muted. Hands still update.") if options["quiet"] else
            tr("白龙短暂提醒一次  ·  剩余 ≤ 10% 时由系统通知",
               "One brief companion alert. System notification at 10% or less."))
    app.label(parent,hint,9,app.muted,anchor="w",pady=(s(4),s(8)))
