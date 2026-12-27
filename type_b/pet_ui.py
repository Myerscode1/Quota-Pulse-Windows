"""Resident rendering for design/type-b/companion-hover/star-tracking.html."""
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
import json
import math
import time
import tkinter as tk

from type_b import budget, pearl, sprites

ATLAS = json.loads((pearl.BRAND / "companion.json").read_text(encoding="utf-8"))
COUNT = 25  # static, eight opening steps, sixteen additional pupil widths


def art_row(scale, height=100):
    return min((r for r in ATLAS["rows"] if r["eye"] <= height-2),
               key=lambda r:abs(r["scale"]-scale), default=ATLAS["rows"][0])


def art_file(theme):
    return pearl.BRAND / ("companion-light.png" if theme=="light" else "companion-dark.png")


@lru_cache(maxsize=4)
def eye_strip(theme, scale, height):
    row = art_row(scale,height)
    n, width = row["eye"], ATLAS["width"]
    data, = sprites._read_pngs([art_file(theme)],ATLAS["height"],True,width)
    # Keep just the needed DPI and release the decoded atlas.
    def line(frame,y):
        start = ((row["y"]+y)*width+frame*n)*4
        return data[start:start+n*4]
    return n, tuple(tuple(line(f,y) for y in range(n)) for f in range(COUNT))


class Eye:
    """Use the companion clock. A new reading does not restart the 4.2s cycle."""
    level = 0.
    phase = 0.
    last = None
    frame = 0

    def sample(self, running, now, reduced):
        dt = 0 if self.last is None else max(0, now-self.last)
        self.last = now
        if reduced:
            self.level = float(running)
            self.phase = 0.
            self.frame = 16 if running else 0
            return
        self.level = min(1.,max(0.,self.level+dt/(.52 if running else -.42)))
        if self.level < 1:
            self.frame = round(8*self.level)
            self.phase = 0.
        else:
            self.phase = (self.phase+dt) % 4.2
            self.frame = 8+round(8*(1-math.cos(math.tau*self.phase/4.2)))


@dataclass(frozen=True)
class Row:
    key: str
    label: str
    value: float | None
    reset: str
    threshold: float | None
    tone: str


def readings(status, options, now):
    en = options.get("language") == "en"
    result = []
    for key, label in (("five_hour","5h left" if en else "5 小时剩余"),
                       ("weekly","Weekly left" if en else "每周剩余")):
        week = key == "weekly"
        value, end = status.get(key), status.get(key+"_reset")
        if not week and value is None and status.get("plan_type") == "pro":
            continue
        reset = "Reset unknown" if en else "暂无重置时间"
        threshold = None
        if week and status.get("weekly_unlimited"):
            result.append(Row(key,label,None,"Unlimited" if en else "无限",None,"unlimited"))
            continue
        if not budget.percent(value) or (end and end<=now):
            result.append(Row(key,label,None,"Unavailable" if en else "暂无读数",None,"missing"))
            continue
        if end and math.isfinite(end):
            try:
                stamp = datetime.fromtimestamp(end)
                today = stamp.date() == datetime.fromtimestamp(now).date()
                when = ("Today" if en else "今天") if today else stamp.strftime("%m/%d" if en else "%m月%d日")
                clock = stamp.strftime("%H:%M")
                reset = f"Resets {when} {clock}" if en else f"{when} {clock} 重置"
            except (OSError, OverflowError, ValueError):
                pass
            if week and options.get("daily_notice",True):
                plan = budget.daily(status,options,now)
                threshold = plan.target if plan else None
            elif not week and options.get("short_notice",True):
                threshold = budget.short_limit(options)
        warn = threshold is not None and (value<=threshold if week else value<threshold)
        tone = "critical" if value<=10 else "warn" if warn else "normal"
        result.append(Row(key,label,value,reset,threshold,tone))
    return tuple(result)


def context_row(ranked, options):
    en = options.get("language")=="en"
    near = [row for row in ranked.values() if row["near"]]
    if not near:
        return None
    count = len(near)
    label = f"{count} near limit" if en else f"上下文 {count} 条临近压缩"
    percent = f'{near[0]["left"]}%'
    detail = percent+" left" if en else "剩余 "+percent
    return Row("context",label,None,detail,None,"warn")


def hover_icons(root, theme, scale):
    row = art_row(scale)
    key = (theme,row["scale"])
    if not hasattr(root, "_hover_icons"):
        root._hover_icons = {}
    if key not in root._hover_icons:
        atlas = tk.PhotoImage(master=root,file=str(art_file(theme)))
        x,y,n = row["eye"]*COUNT,row["y"],row["star"]
        def crop(left,w,h):
            icon = tk.PhotoImage(master=root,width=w,height=h)
            root.tk.call(str(icon),"copy",str(atlas),"-from",left,y,left+w,y+h)
            return icon
        root._hover_icons[key] = dict(weekly=crop(x,n,n),five_hour=crop(x+n,n,n),
                                      pin=crop(x+2*n,row["w"],row["h"]))
    return root._hover_icons[key]

class QuotaCard:
    """One short-lived native canvas. Signs, needle and pupil use the approved SVGs."""
    clear = "#010203"

    def __init__(self, window, options):
        self.window = window
        self.theme = options["theme"]
        self.scale = round(window.winfo_fpixels("1i"))/96
        self.icons = hover_icons(window._root(),self.theme,self.scale)
        window.configure(bg=self.clear)
        window.attributes("-transparentcolor",self.clear)
        self.canvas = tk.Canvas(window,bg=self.clear,highlightthickness=0,bd=0)
        self.canvas.pack()
        self.rows = ()
        self.pointer = None
        self.animate = not options.get("reduced")
        if self.animate:
            window.attributes("-alpha",0.)
            window.after_idle(self.fade_in,time.monotonic())

    def fade_in(self, start):
        t = min(1.,(time.monotonic()-start)/.16)
        self.window.attributes("-alpha",1-(1-t)**3)
        if t<1:
            self.window.after(16,self.fade_in,start)

    def s(self,n):
        return round(n*self.scale)

    def update(self, rows):
        if rows == self.rows:
            return False
        self.rows = rows
        self.pointer = None
        self.width = self.s(218)
        self.height = self.s(6+sum(40 if row.key=="context" else 81 for row in rows))
        pad = self.s(6)
        self.canvas.configure(width=self.width+2*pad,height=self.height+2*pad)
        return True

    def draw(self, pet, xy):
        x,y=xy
        left,top,right,bottom=pet
        s=self.s
        pad=s(6)
        w,h=self.width,self.height
        # Anchor the point to the pet even when the box is clamped at a screen edge.
        if y+h+2*pad<=top or y>=bottom:
            side = "bottom" if y<top else "top"
            pos = min(w-s(17),max(s(17),(left+right)//2-x-pad))
        else:
            side = "right" if x<left else "left"
            pos = min(h-s(17),max(s(17),(top+bottom)//2-y-pad))
        if self.pointer == (side,pos):
            return
        self.pointer = side,pos
        canvas=self.canvas
        canvas.delete("all")
        c=pearl.COLORS[self.theme]
        light=self.theme=="light"
        bg="#ffffff" if light else "#191b28"
        border=c["border-strong"]
        a,b=pad+w,pad+h
        r=s(10)
        canvas.create_polygon(pad+r,pad,a-r,pad,a,pad,a,pad+r,a,b-r,a,b,a-r,b,
                              pad+r,b,pad,b,pad,b-r,pad,pad+r,pad,pad,
                              smooth=True,splinesteps=12,fill=bg,outline=border)
        mid=pos+pad
        points={"bottom":(mid-pad,b-1,mid,b+pad-1,mid+pad,b-1),
                "top":(mid-pad,pad+1,mid,1,mid+pad,pad+1),
                "right":(a-1,mid-pad,a+pad-1,mid,a-1,mid+pad),
                "left":(pad+1,mid-pad,1,mid,pad+1,mid+pad)}[side]
        canvas.create_polygon(*points,fill=bg)
        canvas.create_line(*points,fill=border)
        x0,x1=pad+s(15),a-s(15)
        for index,row in enumerate(self.rows):
            y0=pad+s(3+81*index)
            if index:
                canvas.create_line(x0,y0,x1,y0,fill=border)
            if row.key=="context":
                ink = c["accent-gold"] if row.tone=="warn" else c["text-secondary"]
                mid=y0+s(20)
                canvas.create_polygon(x0,mid,x0+s(5),mid-s(6),x0+s(10),mid,x0+s(5),mid+s(6),
                                      fill="",outline=ink,width=max(1,s(1.3)))
                canvas.create_text(x0+s(16),mid,text=row.label,anchor="w",fill=c["text-primary"],
                                   font=("Microsoft YaHei UI",-s(11)))
                canvas.create_text(x1,mid,text=row.reset,anchor="e",fill=ink,
                                   font=("Microsoft YaHei UI",-s(11.5)))
                continue
            normal=c["accent-wk"] if row.key=="weekly" else ("#08765e" if light else "#61d9bb")
            ink={"warn":c["accent-gold"],"critical":c["accent-rose"],
                 "missing":c["text-muted"]}.get(row.tone,normal)
            canvas.create_image(x0,y0+s(17),image=self.icons[row.key],anchor="w")
            canvas.create_text(x0+s(20),y0+s(17),text=row.label,anchor="w",fill=c["text-primary"],
                               font=("Microsoft YaHei UI",-s(13)))
            canvas.create_text(x0,y0+s(36),text=row.reset,anchor="w",fill=c["text-secondary"],
                               font=("Microsoft YaHei UI",-s(11.5)))
            val = ("∞" if row.tone=="unlimited" else "—") if row.value is None else f"{row.value:g}"
            end=x1
            if row.value is not None:
                unit=canvas.create_text(x1,y0+s(29),text="%",anchor="e",fill=ink,
                                        font=("Segoe UI",-s(14),"bold"))
                end=canvas.bbox(unit)[0]+1
            canvas.create_text(end,y0+s(26),text=val,anchor="e",fill=ink,
                               font=("Segoe UI",-s(23 if len(val)<=3 else 18),"bold"))
            if row.value is None:
                continue
            bar=y0+s(67)
            thick=s(5)
            def stroke(fraction,color):
                length=round((x1-x0)*fraction)
                if length:
                    radius=min(length,thick)/2
                    canvas.create_line(x0+radius,bar,x0+max(radius+.1,length-radius),bar,
                                       capstyle="round",width=2*radius,fill=color)
            stroke(1,"#e3e1fa" if light else "#34374c")
            stroke(row.value/100,ink)
            if row.threshold is not None:
                pin=self.icons["pin"]
                canvas.create_image(x0+round((x1-x0)*row.threshold/100),bar-round(pin.height()*21/24),
                                    anchor="n",image=pin)
