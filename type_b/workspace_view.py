"""Offline Lucian/Bklit workspace with a scoped native message bridge."""
from pathlib import Path
from queue import Empty
import ctypes
import json
import time
import tkinter as tk
from types import SimpleNamespace
from type_b import analytics, budget, consumption, drawer, quick, tasks, usage_view
from type_b import context_usage

UI=Path(__file__).with_name("workspace_ui")
CHOICES = {
    "theme": ("dark","light"), "language": ("zh","en"),
    "tray_mode": ("dual","short","weekly","auto","logo"), "tray_tip": ("custom","native"),
    "quiet": (False,True), "unlimited_if_missing": (False,True),
    "context_lead": context_usage.LIMITS,
    "pet_visible": (True,False), "focus": (False,True), "reduced": (False,True)
}


BEHAVIOR = {"pet_visible":(True,False),"sleep":(True,False),"focus":(False,True),"roam":(False,True),
            "reduced":(False,True),"idle_minutes":range(1,121)}


def document():
    css=(UI/"workspace.css").read_text(encoding="utf8")
    css+="\n"+(UI/"lucian.css").read_text(encoding="utf8")
    code=(UI/"bundle.js").read_text(encoding="utf8").replace("</script",r"<\/script")
    return ('<!doctype html><html><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
            'style-src \'unsafe-inline\'; script-src \'unsafe-inline\'; img-src data:">'
            '<title>StellaQuota</title><style>'+css+'</style></head><body><div id="root"></div>'
            '<script>'+code+'</script></body></html>')


def series(history,now,seconds,cycle):
    """Use the same sampling, gap, and reset rules as the native history."""
    start=now-seconds
    runs,resets=drawer._series(history,start,now)
    points=analytics._history(history,start,now)
    count={18000:20,86400:24,604800:28}[seconds]
    bars=analytics._bars(points,start,now,count)
    drops=analytics._usage_bins(points,start,now,7 if seconds==604800 else 24)
    pace=list(analytics._reference_periods(points,start,now,cycle*60)) if points else []
    # Collapse redundant horizontal steps without removing real changes or gaps.
    lines=[]
    for run in runs:
        if lines:
            lines.append([run[0][0],None])
        for i,(t,v) in enumerate(run):
            if 0<i<len(run)-1 and run[i-1][1]==v==run[i+1][1]:
                continue
            lines.append([t,v])
    return dict(start=start,end=now,lines=lines,points=points,pace=pace,resets=sorted(resets),
                bars=[bars.get(i) for i in range(count)],
                drops=[drops.get(i) for i in range(7 if seconds==604800 else 24)])


def panel_logo(app, now):
    running = app.connected and any(t["status"] == "working" for t in app.tasks)
    return budget.logo_state(app.data, app.prefs, now, running)


def snapshot(app,page,now):
    d=app.data
    state=dict(page=page,logo=panel_logo(app,now),now=now,theme=app.prefs["theme"],en=app.prefs.get("language")=="en",
               reduced=app.prefs.get("reduced",False),connected=app.connected,
               approval=app.approval_pending,source=d.get("source"),error=bool(d.get("error")),
               observed=d.get("observed"),plan=d.get("plan_type"),periods=[])
    state.update(busy=getattr(app,"busy",False),
                 monitor=getattr(app,"monitor","online" if app.connected else "unconfirmed"),
                 monitorText="" if app.connected else tasks.monitor_message(app),
                 checked=getattr(app,"task_checked",None),
                 pending=sum(t["status"]=="interaction" for t in app.tasks))
    if page=="analytics":
        return state
    if page=="companion":
        state["settings"]={k:app.prefs.get(k,10 if k=="idle_minutes" else values[0])
                           for k,values in BEHAVIOR.items()}
        state["preview"]=getattr(app,"preview_action","idle")
        return state
    if page in ("quick","tasks","overview"):
        contexts = context_usage.ranked(getattr(app,"contexts",{}),app.prefs)
        state["nearCount"] = sum(row["near"] for row in contexts.values())
        state["contexts"] = list(contexts.values()) if page=="tasks" else list(contexts.values())[:1]
    if page=="quick":
        state.update(expanded=getattr(app,"expanded",True),stacked=not getattr(app,"extra",True),
                     working=sum(t["status"]=="working" for t in app.tasks),
                     expires=sorted(t for t in d.get("expires") or [] if t>now))
    if page=="settings":
        state["settings"]={k:app.prefs.get(k,values[0]) for k,values in CHOICES.items()}
        return state
    if page in ("tasks","overview"):
        state["tasks"]=[dict(title=t.get("title") or app.tr("本机会话","Local chat"),
                            status=t["status"],project=t.get("project"),model=t.get("model"),
                            started=t.get("started"),duration=tasks.elapsed(t,now))
                        for t in app.tasks]
    if page=="tasks":
        return state
    if page=="history":
        state["initialCycle"]=getattr(app,"history_cycle",None)
    plan=budget.daily(d,app.prefs,now)
    if plan:
        # Only remaining allowance is clamped. Usage must include any overrun.
        state["budget"]=dict(used=round(max(0,plan.opening-d["weekly"]),1),
                             left=round(max(0,d["weekly"]-plan.target),1),
                             target=plan.target,amount=plan.amount,opening=plan.opening)
    state.update(credits=d.get("credits"),expiry=min((t for t in d.get("expires",[]) if t>now),default=None))
    for key,cycle in (("weekly",10080),("five_hour",300)):
        history=app.history.get(cycle,[])
        if cycle==300 and quick.week_only(d) and not (page=="history" and history):
            continue
        reset=d.get(key+"_reset")
        value=d.get(key) if not reset or reset>now else None
        forecast=quick.insight(app,key,now)
        unlimited=quick.unlimited(app,key)
        if unlimited:
            history=[]
        ranges=[86400,604800] if page=="history" else []
        usage={}
        if page=="history" or (page=="quick" and state["expanded"]):
            usage["hours"]=consumption.distribution(history,now,False)
        if page=="history":
            usage["days"]=consumption.distribution(history,now,True)
        report=forecast.report
        error=report.robust_mae if report.model=="robust" else report.baseline_mae
        state["periods"].append(dict(cycle=cycle,value=value,unlimited=unlimited,
            usage=usage,score=dict(count=report.count,mae=error,reference=report.unchanged_mae),
            marker=budget.marker(d,app.prefs,now,key) if page=="quick" else None,
            reset=reset if reset and reset>now else None,estimate=forecast.text,risk=forecast.risk,
            detail=analytics._forecast_rows(app,key,now,forecast),speed=forecast.pace,
            ranges={str(seconds):series(history,now,seconds,cycle) for seconds in ranges}))
    return state


class Dashboard(usage_view.UsageView):
    """Unmodified dashboard renderer, hosted inside the shared workspace rail."""
    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.show_loading(app.tr("正在加载用量分析…", "Loading usage analytics…"))

    @staticmethod
    def document():
        return usage_view.document().replace('<header>', '<header class="embedded">').replace(
            '</style>', 'header.embedded .brand{display:none}header.embedded{justify-content:flex-end}</style>')

    def fail(self):
        self.close()
        host=self.app.usage
        if getattr(host,"dashboard",None) is self and host.page=="analytics":
            self.app.toggle_history()


class Workspace(usage_view.UsageView):
    """Bounds-checked native content and page-scoped settings."""
    slot=dashboard=preview=slot_page=cover=None
    document=staticmethod(document)

    def __init__(self,parent,app,page):
        self.page=page
        self.ids=[]
        self.rev=0
        super().__init__(parent,app)
        self.frame.configure(bg=app.bg)
        if page=="quick":
            self.frame.lower()
        else:
            self.show_loading(app.tr("正在加载用量分析…", "Loading usage analytics…") if page=="analytics"
                              else app.tr("正在打开工作区…", "Opening workspace…"))
        self.frame.after_cancel(self.timer)
        self.timer=None
        self.frame.bind("<Map>",self.on_map)
        if self.frame.winfo_ismapped():
            self.on_map(None)

    def on_map(self,event):
        if not self.closed and self.timer is None and not self.process:
            self.timer=self.frame.after_idle(self.start)

    def clear_slot(self):
        if self.dashboard:
            self.dashboard.close()
        if self.slot and self.slot.winfo_exists():
            self.slot.destroy()
        self.slot=self.dashboard=self.preview=self.slot_page=None

    def layout_slot(self,msg):
        if (self.page not in ("analytics","companion") or msg.get("page")!=self.page
                or self.app.usage is not self):
            return
        if msg.get("visible") is False:
            if self.slot:
                self.slot.place_forget()
            return
        bounds=[msg.get(key) for key in ("x","y","w","h")]
        if not all(type(v) in (int,float) and 0<=v<=1 for v in bounds):
            return
        x,y,w,h=bounds
        if not w or not h or x+w>1.001 or y+h>1.001:
            return
        if not self.slot:
            self.slot_page=self.page
            self.slot=tk.Frame(self.frame.master,bg=self.app.surface)
        self.slot.place(relx=x,rely=y,relwidth=w,relheight=h)
        self.slot.lift()
        if self.page=="analytics" and not self.dashboard:
            self.dashboard=Dashboard(self.slot,self.app)
        elif self.page=="companion" and not self.preview:
            from type_b import companion
            self.preview=companion.render(self.slot,self.app,embedded=True)
            self.send_tiles=True
            self.update()

    def close(self,event=None):
        self.clear_slot()
        self.hide_loading()
        if not self.closed and self.timer is None:
            self.closed=True
            return
        super().close(event)

    def update(self,force=False,error=False):
        if self.closed or not self.process:
            return
        app=self.app
        if self.slot_page and self.slot_page!=self.page:
            self.clear_slot()
        if self.dashboard:
            self.dashboard.update(force=force,error=error)
        if self.scope!=app.scope:
            self.scope=app.scope
            self.send_tiles=True
            self.session+=1
            self.rev+=1
        ids=[t["thread_id"] for t in app.tasks] if self.page in ("tasks","overview") else []
        context_ids=list(context_usage.ranked(getattr(app,"contexts",{}),app.prefs))
        if context_ids != getattr(self,"context_ids",[]):
            self.rev+=1
        self.context_ids=context_ids
        if ids!=self.ids:
            self.rev+=1
            self.ids=ids
        state=snapshot(app,self.page,time.time())
        if self.preview:
            _,reduced,tiles=self.preview
            reduced.set(state["reduced"])
            if self.send_tiles:
                state["motions"]=tiles
                self.send_tiles=False
        state["rev"]=self.rev
        state["session"]=self.session
        self.outgoing.put(json.dumps(state,allow_nan=False,separators=(",",":")).encode())

    def owns_focus(self):
        if self.closed or not self.process:
            return False
        user=ctypes.windll.user32
        pid=ctypes.c_ulong()
        hwnd=user.GetForegroundWindow()
        user.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
        return (hwnd==self.app.window.handle or pid.value==self.process.pid
                or bool(user.IsChild(self.frame.winfo_id(),hwnd)))

    def fail(self):
        self.close()
        if self.app.usage is self:
            self.app.usage=None
            self.app.native_workspace=True
            self.app.view_key=None
            self.app.root.after_idle(self.app.redraw)
        if self.app.drawer_view is self:
            self.app.drawer_view=None
            self.app.native_quick=True
            self.app.view_key=None
            self.app.root.after_idle(self.app.redraw)
        if self.frame.winfo_exists():
            self.frame.destroy()

    def tick(self):
        if self.closed:
            return
        app=self.app
        try:
            while True:
                msg=self.messages.get_nowait()
                if msg["action"]=="failed":
                    self.fail()
                    return
                if msg["action"]=="painted":
                    if not self.painted:
                        self.frame.lift()
                        self.hide_loading()
                        if self.slot:
                            self.slot.lift()
                    self.painted=msg.get("page",True)
                if msg["action"]!="workspace":
                    continue
                dest=msg.get("dest")
                if dest=="slot":
                    self.layout_slot(msg)
                    continue
                if dest=="motion" and self.page=="companion" and self.preview:
                    self.preview[0](msg.get("key"))
                    self.update()
                    continue
                if self.page=="quick" and dest=="expand":
                    app.toggle_expand()
                    continue
                if self.page=="quick" and dest=="drag":
                    x,y=app.root.winfo_pointerxy()
                    event=SimpleNamespace(widget=self.frame,x_root=x,y_root=y)
                    phase=msg.get("phase")
                    if phase=="start":
                        app.press(event)
                    elif phase=="move":
                        app.drag(event)
                    elif phase=="end":
                        app.release(event)
                    continue
                if dest=="preference" and self.page in ("settings","companion"):
                    choices=CHOICES if self.page=="settings" else BEHAVIOR
                    key,value=msg.get("key"),msg.get("value")
                    if isinstance(key,str) and any(type(value) is type(v) and value==v
                                                   for v in choices.get(key,())):
                        app.save(**{key:value})
                    continue
                if dest=="recheck" and self.page in ("quick","overview","tasks"):
                    app.recheck_tasks()
                    continue
                if dest=="refresh":
                    if not app.busy:
                        app.refresh()
                    continue
                if dest=="history":
                    cycle=msg.get("cycle")
                    if self.page=="analytics":
                        app.toggle_history()
                    else:
                        app.open_history(cycle if cycle in (300,10080) else None)
                    break
                if dest in ("tasks","analytics","overview","companion","settings","quick"):
                    if dest=="analytics" and self.page=="history":
                        app.toggle_history()
                    else:
                        app.go(dest)
                    break
                if dest=="escape":
                    app.root.destroy()
                    return
                index=msg.get("index")
                if (dest=="context" and self.page in ("quick","tasks","overview")
                        and msg.get("rev")==self.rev and type(index) is int
                        and 0<=index<len(self.context_ids) and (self.page=="tasks" or index==0)
                        and self.context_ids==list(context_usage.ranked(app.contexts,app.prefs))):
                    app.jump(self.context_ids[index])
                    break
                if (dest=="task" and msg.get("rev")==self.rev and type(index) is int
                        and 0<=index<len(self.ids) and index<len(app.tasks)
                        and self.ids[index]==app.tasks[index]["thread_id"]):
                    app.jump(self.ids[index])
                    break
        except Empty:
            pass
        if self.closed:
            return
        if not self.painted and time.monotonic()-self.started>12:
            self.fail()
        else:
            self.timer=self.frame.after(64,self.tick)
