"""White Dragon motion preview and shared PNG sprite loader."""
import time
import tkinter as tk
from functools import lru_cache
from math import cos, pi, sin
from type_b import art, exhausted, motion, sprites
from type_b.motion import frame_index
from pet_visuals import quota_box, quota_tooltip_text, update_quota


def drag_preview(cycle, sign):
    """Pull, stop with the button down, then ease into the next turn."""
    t = cycle % 2.15
    if t < 1.2:
        angle = pi*t/2.4
        progress = .76*(1-cos(angle))
        speed = .76*pi/2.4*sin(angle)
    elif t < 1.75:
        progress,speed = .76,0.
    else:
        u = (t-1.75)/.4
        progress = .76+.24*u*u*(3-2*u)
        speed = .24*6*u*(1-u)/.4
    if cycle >= 2.15:
        progress,speed = 1-progress,-speed
    return sign*progress,sign*speed*480


def load_frames(master):
    painter = sprites.Painter(premultiplied=False)
    return {name: [tk.PhotoImage(master=master, data=sprites.preview_png(frame), format="png")
                   for frame in painter.original[name]]
            for name in sprites.COUNTS}


def preview_options(tr):
    return [
        ("idle", tr("自然待机", "Idle"), tr("左右轻抚头发，或左键轻戳白龙", "Stroke her hair or click to poke")),
        ("magic", tr("持续施法", "Casting"), tr("Codex 正在工作", "Codex is working")),
        ("pending", tr("等待交互", "Needs you"), tr("问号提示有提问或审批待处理", "A question or approval needs attention")),
        ("hover", tr("悬停额度", "Quota hover"), tr("悬停 0.4 秒查看剩余额度和重置时间", "Hover for 0.4 s for quota and reset times")),
        ("right", tr("拖拽飞行", "Drag"), tr("拖动后按住停顿，观察手脚回摆和左右转身", "Pause mid-drag to see the limbs settle before each turn")),
        ("landing", tr("落地缓冲", "Landing"), tr("松手后展翅减速，屈膝落地，再收翼站稳", "Brakes, lands softly and folds her wings")),
        ("roam", tr("自主移动", "Roaming"), tr("启用后，空闲时偶尔短距离移动", "Short idle flights when roaming is on")),
        ("sleep", tr("站立睡眠", "Sleeping"), tr("睡着后点「自然待机」，看她慢慢醒来", "Once asleep, select Idle to watch her wake up")),
        ("empty", tr("额度用尽", "Out of quota"), tr("归零后右键白龙，可提前恢复普通桌宠", "Right-click the pet to resume before reset")),
        ("online", tr("额度恢复", "Back online"), tr("所有适用额度恢复可用后，白龙眨眼舒翼", "A blink and a stretch once all limits are available")),
    ]


def preview_frame(action,painter,config):
    covers = {"hover":"idle","roam":"left","online":"idle"}
    if action == "empty":
        frame = painter.frame(exhausted.idle_pose(1))
    elif action == "landing":
        sample = motion.Motion(config)
        sample.sample("right",0,velocity=240)
        sample.sample("idle",1)
        frame = painter.frame(sample.sample("idle",1+.44*config.landing_ms/1000))
    else:
        frame = painter.original[covers.get(action,action)][0]
    return frame


def render(parent, app, *, embedded=False):
    tr, s = app.tr, app.s

    def label(widget, text, size=10, color=None, bold=False):
        return tk.Label(widget, text=text, bg=widget.cget("bg"), fg=color or app.text,
                        font=("Microsoft YaHei UI", size, "bold" if bold else "normal"), anchor="w")

    preview = parent
    if not embedded:
        label(parent, tr("动作预览与桌面伙伴行为", "Motion preview & companion behavior"),
              10, app.muted).pack(anchor="w", pady=(0, s(14)))
        top = tk.Frame(parent, bg=app.bg)
        top.pack(fill="x")
        top.grid_columnconfigure(0, weight=1, uniform="companion")
        top.grid_columnconfigure(1, weight=1, uniform="companion")
        preview = tk.Frame(top, bg=app.surface, highlightbackground=app.border, highlightthickness=1)
        preview.grid(row=0, column=0, sticky="nsew", padx=(0, s(8)))
        settings = tk.Frame(top, bg=app.surface, highlightbackground=app.border, highlightthickness=1)
        settings.grid(row=0, column=1, sticky="nsew", padx=(s(8), 0))
    config = art.read()
    painter = sprites.Painter(premultiplied=False)

    # Retain a full breathing cycle and leave room for blinks and transitions.
    @lru_cache(maxsize=motion.BREATH_FRAMES + 16)
    def image(pose):
        return tk.PhotoImage(master=preview, data=sprites.preview_png(painter.frame(pose)), format="png")

    animator = motion.Motion(config)
    active = {"action": "idle", "start": time.monotonic(), "timer": None}
    options = preview_options(tr)
    if not embedded:
        heading = tk.Frame(preview,bg=app.surface)
        heading.pack(fill="x",padx=s(14),pady=(s(12),0))
        caption = label(heading,options[0][1],12,app.lav,True)
        caption.pack(side="left")
    stage = tk.Canvas(preview, width=s(260), height=max(282,214+s(94)), bg=app.surface, highlightthickness=0)
    stage.pack(fill="both",expand=True) if embedded else stage.pack(fill="x", padx=s(8))
    sprite = stage.create_image(0, 0, anchor="center", image=image(motion.Pose("idle")))
    tooltip = tk.Frame(stage)
    rows = quota_box(tooltip, app.prefs.get("theme","dark"))
    last_quota = None
    if not embedded:
        note = label(preview, options[0][2], 10, app.muted)
        note.pack(anchor="w", padx=s(14), pady=(0, s(12)))

        label(settings, tr("桌宠行为", "Companion behavior"), 12, app.text, True).pack(
            anchor="w", padx=s(14), pady=(s(12), s(9)))
        sleep = tk.BooleanVar(master=settings, value=app.prefs.get("sleep", True))
    reduced = tk.BooleanVar(master=preview, value=app.prefs.get("reduced", False))
    if not embedded:
        focus = tk.BooleanVar(master=settings, value=app.prefs.get("focus", False))
        roam = tk.BooleanVar(master=settings, value=app.prefs.get("roam", False))
        minutes = tk.IntVar(master=settings, value=max(1, min(120, app.prefs.get("idle_minutes", 10))))

        def check(text, variable, key):
            row = tk.Frame(settings, bg=app.surface)
            row.pack(fill="x",padx=s(14),pady=s(3))
            widget = tk.Checkbutton(row, text=text, variable=variable,
                                    command=lambda: app.save(**{key: variable.get()}),
                                    bg=app.surface, fg=app.text, activebackground=app.surface,
                                    activeforeground=app.lav, selectcolor=app.elevated, anchor="w",
                                    font=("Microsoft YaHei UI", 10), cursor="hand2", bd=0,
                                    highlightbackground=app.surface,highlightcolor=app.lav,highlightthickness=1)
            widget.pack(side="left",fill="x",expand=True)
            state=label(row,"",9,app.muted)
            state.pack(side="right")
            def reflect(*_):
                on=variable.get()
                state.configure(text=tr("已开启","On") if on else tr("关闭","Off"),
                                fg=app.lav if on else app.muted)
            trace=variable.trace_add("write",reflect)
            widget.bind("<Destroy>",lambda _:variable.trace_remove("write",trace))
            state.bind("<Button-1>",lambda _:widget.invoke())
            state.configure(cursor="hand2")
            reflect()

        check(tr("启用空闲睡眠", "Sleep when idle"), sleep, "sleep")
        interval = tk.Frame(settings, bg=app.surface)
        interval.pack(fill="x", padx=s(14), pady=s(5))
        label(interval, tr("入睡等待（分钟）", "Sleep after (minutes)"), 10, app.muted).pack(side="left")

        def adjust(delta):
            value = max(1, min(120, minutes.get() + delta))
            minutes.set(value)
            app.save(idle_minutes=value)

        for text, delta in (("＋", 1), ("−", -1)):
            if delta < 0:
                tk.Label(interval, textvariable=minutes, **{"bg": app.surface, "fg": app.lav},
                         font=("Microsoft YaHei UI", 11, "bold"), width=3).pack(side="right")
            tk.Button(interval, text=text, command=lambda d=delta: adjust(d), bg=app.bg, fg=app.text,
                      activebackground=app.surface, activeforeground=app.text, relief="flat",
                      font=("Microsoft YaHei UI", 10), width=3).pack(side="right")
        visible = tk.BooleanVar(master=settings, value=app.prefs.get("pet_visible", True))
        check(tr("显示桌宠", "Show companion"), visible, "pet_visible")
        check(tr("减少动画", "Reduce motion"), reduced, "reduced")
        check(tr("专注模式（隐藏状态栏）", "Focus mode (hide status bar)"), focus, "focus")
        check(tr("允许空闲时自主移动", "Allow roaming when idle"), roam, "roam")
        label(settings, tr("应用后，正在运行的桌宠会自动更新。", "Changes apply to the running companion."),
              9, app.muted).pack(anchor="w", padx=s(14), pady=(s(6), s(14)))

        bar=tk.Frame(parent,bg=app.bg)
        bar.pack(fill="x",pady=(s(16),s(8)))
        label(bar,tr("动作预览","Motion previews"),11,app.text,True).pack(side="left")
        label(bar,tr("点选播放 · 再点重播","Select to play · Click again to replay"),9,app.muted).pack(side="right")
        choices = tk.Frame(parent, **{"bg": app.bg})
        choices.pack(fill="x")
    buttons = {}
    def cover(action):
        frame = preview_frame(action,painter,config)
        return tk.PhotoImage(master=preview,data=sprites.thumbnail(frame,s(config.thumbnail_size),0),format="png")

    def pet_demo():
        nonlocal animator
        # Replay the gesture through the same detector as the desktop.
        animator = motion.Motion(config)
        active["stroke"] = time.monotonic()

    if not embedded:
        pat = tk.Button(heading,text=tr("摸头演示","Pet demo"),command=pet_demo,
                        font=("Microsoft YaHei UI",9),bg=app.border,fg=app.lav,
                        activebackground=app.border,activeforeground=app.text,
                        relief="flat",highlightthickness=0,padx=s(7),pady=0,cursor="hand2")
    def tap_point(event):
        if active["action"]!="idle" or reduced.get() or active["stroke"] is not None:
            return None
        x,y = stage.coords(sprite)
        point = event.x-x+sprites.W/2,event.y-y+sprites.H/2
        if animator.last_pose and sprites.hit_sprite(painter.frame(animator.last_pose),point):
            return point

    def press(event):
        active["press"] = (event.x,event.y,time.monotonic()) if tap_point(event) else None

    def check_drag(event):
        start = active.get("press")
        if start and (event.x-start[0])**2+(event.y-start[1])**2>25:
            active["press"] = None

    def release(event):
        check_drag(event)
        start = active.pop("press",None)
        point = tap_point(event) if start else None
        if point:
            now = time.monotonic()
            animator.poke(now,point[0]-motion.EYE_CENTER[0],now-start[2])

    stage.bind("<ButtonPress-1>",press)
    stage.bind("<B1-Motion>",check_drag)
    stage.bind("<ButtonRelease-1>",release)

    def select(action, title, description):
        nonlocal animator
        active.pop("press",None)
        app.preview_action = action
        active.update(action=action, start=time.monotonic(), stroke=None)
        if not embedded:
            if action=="idle":
                pat.pack(side="right")
            else:
                pat.pack_forget()
        current = animator.last_pose
        continuing = current and (current.notice is not None or current.nod is not None
                                  or current.action == "idle" and current.breath is not None)
        # Start the hover demo before the first random idle blink. Otherwise
        # the desktop's recent-blink guard can hide the demonstrated blink.
        if (action == "hover" or (action == "magic" and not continuing)
                or (action == "sleep" and (not motion.can_takeoff(current) or current.drowsy
                                          or current.touchdown is not None))
                or (action in ("right","landing") and not motion.can_takeoff(current))
                or (action == "pending" and animator.action == "pending")):
            # A repeat click replays the entrance. From live idle retain the
            # exact stance, just like the resident companion.
            animator = motion.Motion(config)
            animator.sample("idle",active["start"])
        tooltip.place_forget()
        if not embedded:
            caption.configure(text=title)
            note.configure(text=description)
            for name, button in buttons.items():
                button.configure(bg=app.elevated if name == action else app.surface,
                                 highlightbackground=app.lav if name == action else app.surface,
                                 fg=app.lav if name == action else app.text)
    if not embedded:
        for index, (action, title, description) in enumerate(options):
            column = index % 4
            choices.grid_columnconfigure(column, weight=1, uniform="motion")
            miniature = cover(action)
            card = tk.Button(choices, text=title, image=miniature, compound="top",
                             bg=app.elevated if index==0 else app.surface, fg=app.lav if index==0 else app.text,
                             activebackground=app.elevated, activeforeground=app.lav, relief="flat",
                             highlightthickness=1,highlightcolor=app.lav,
                             highlightbackground=app.lav if index == 0 else app.surface,
                             font=("Microsoft YaHei UI", 10), cursor="hand2", padx=s(6), pady=s(6),
                             command=lambda a=action, b=title, c=description: select(a, b, c))
            card.image = miniature
            card.grid(row=index//4, column=column, sticky="nsew",
                      padx=(0 if column == 0 else s(5), 0),pady=(0,s(5)))
            buttons[action] = card
    next_check = 0
    def animate():
        nonlocal last_quota, next_check, config
        now = time.monotonic()
        if now >= next_check:
            next_check = now + 1
            tuning = art.updated(config)
            if tuning != config:
                config = animator.config = tuning
                image.cache_clear()
                for name, button in buttons.items():
                    button.image = cover(name)
                    button.configure(image=button.image)
        elapsed = now - active["start"]
        action = active["action"]
        width = max(stage.winfo_width(), 1 if embedded else s(260))
        x, y = width / 2, max(141,stage.winfo_height()/2)
        velocity = 0.
        pointer = None
        sleep_in = None
        quota_visible = False
        if action in ("empty", "online"):
            stage.coords(sprite, x, y)
            if action == "online":
                t = elapsed % 5 - .7
                if reduced.get() or t >= exhausted.ONLINE_FRAMES/30:
                    pose = motion.Pose("idle", breath=0)
                elif t < 0:
                    pose = exhausted.idle_pose(1)
                else:
                    pose = motion.Pose("online", int(t*30))
            else:
                pose = exhausted.idle_pose(elapsed, reduced.get())
            stage.itemconfigure(sprite, image=image(pose))
            active["timer"] = stage.after(200 if reduced.get() else 33, animate)
            return
        if action == "sleep" and not reduced.get() and elapsed < motion.BEDTIME_SECONDS:
            action = "idle"
            sleep_in = motion.BEDTIME_SECONDS-elapsed
        elif action == "hover":
            action = "idle"
            y = max(y,stage.winfo_height()-104)
            if elapsed >= .4:
                text = quota_tooltip_text(app.data, language=app.prefs.get("language","zh"))
                if text != last_quota:
                    update_quota(rows,text)
                    last_quota = text
                    tooltip.update_idletasks()
                    stage.configure(height=max(214+tooltip.winfo_reqheight(),282))
                tooltip.place(relx=.5,y=round(y-106),anchor="s")
                quota_visible = True
        elif action == "landing":
            # Alternate the two approaches. Give the launch time to reach
            # cruising speed and keep the release point fixed until rest.
            cycle,phase = divmod(elapsed,2.8)
            sign = 1 if cycle%2==0 else -1
            action = "idle"
            if not reduced.get():
                x += sign*min(s(38),max(0,(width-192)/2))*(min(phase/1.2,1)**2*2-1)
                if phase < 1.2:
                    action = "right" if sign>0 else "left"
                    velocity = sign*360*phase
                    pointer = (sign*180*phase**2,0.)
        elif action == "roam":
            phase = (elapsed % 5.6)/2.8
            sign = 1 if phase < 1 else -1
            t = min(1.,(phase % 1)*1.5)
            travel = min(80,max(0,width-192))
            if not reduced.get():
                x += sign*travel*(t*t*(3-2*t)-.5)
                velocity = sign*travel*6*t*(1-t)*1.5/2.8
            action = ("right" if sign>0 else "left") if t<1 and not reduced.get() else "idle"
        elif action == "right" and not reduced.get():
            # Leave a full pair of wingbeats on each side after launch/turn.
            cycle = elapsed % 5.25
            if cycle < 4.3:
                sign = 1 if elapsed % 10.5 < 5.25 else -1
                progress,velocity = drag_preview(cycle,sign)
                x += progress*min(s(45), max(0, (width-192)/2))
                pointer = (480*progress,0.)
                action = "right" if (cycle < 2.15)==(sign>0) else "left"
            else:
                action = "idle"
        # The quota card replays a stationary pointer beside the right cheek.
        cursor = (32,-9) if active["action"]=="hover" else None
        if active["action"]=="idle" and reduced.get():
            active["stroke"] = None
            if not embedded and pat["state"]!="disabled":
                pat.configure(state="disabled")
        elif active["action"]=="idle":
            if not embedded and pat["state"]=="disabled":
                pat.configure(state="normal")
            px,py = stage.winfo_pointerxy()
            px,py = px-stage.winfo_rootx(),py-stage.winfo_rooty()
            if "press" not in active and 0<=px<stage.winfo_width() and 0<=py<stage.winfo_height():
                cursor = (px-x+sprites.W/2-motion.EYE_CENTER[0],
                          py-y+sprites.H/2-motion.EYE_CENTER[1])
            if active["stroke"] is not None:
                u = (now-active["stroke"])/.95
                if u<1:
                    cursor = (-22*cos(2*pi*u),-37)
                else:
                    active["stroke"] = None
        pose = animator.sample(action, now, reduced.get(), velocity, pointer=pointer,
                               sleep_in=sleep_in,cursor=cursor,quota_visible=quota_visible)
        stage.coords(sprite, x, y)
        stage.itemconfigure(sprite, image=image(pose))
        delay = animator.next_delay(pose,time.monotonic(),reduced.get())
        active["timer"] = stage.after(delay, animate)

    def cleanup(event):
        if event.widget is stage and active["timer"] is not None:
            stage.after_cancel(active["timer"])

    stage.bind("<Destroy>", cleanup)
    select(*next((item for item in options if item[0]==getattr(app,"preview_action","idle")),options[0]))
    animate()
    if embedded:
        def play(name):
            if name=="pat" and active["action"]=="idle" and not reduced.get():
                pet_demo()
            for item in options:
                if item[0]==name:
                    select(*item)
                    break

        return play, reduced, preview_tiles(options, painter, config)


def preview_tiles(options,painter,config):
    import base64
    return [dict(id=name,label=label,note=note,img=base64.b64encode(
        sprites.thumbnail(preview_frame(name,painter,config),92,0)).decode("ascii"))
            for name,label,note in options]
