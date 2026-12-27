"""Shared desktop and motion-gallery overlays."""
from datetime import datetime
import math
import time
import tkinter as tk


def badge_phase(elapsed, cfg, reduced=False):
    if reduced:
        return .92, 0
    t = min(1, max(0,elapsed*1000/cfg.badge_entry_ms))
    t = t*t*(3-2*t)
    return t*(.90+.04*math.cos(elapsed*math.tau/cfg.badge_breath_s)), round(4*(1-t))


def draw_question(canvas, x=None, y=None, scale=1, opacity=1):
    """Composite the glass colors against the real preview background."""
    if x is None:
        x, y = int(canvas["width"])/2, int(canvas["height"])/2
    bg = [v//257 for v in canvas.winfo_rgb(canvas["bg"])]
    def ink(hex_color):
        rgb = bytes.fromhex(hex_color)
        return "#"+"".join(f"{round(a+(b-a)*opacity):02x}" for a,b in zip(bg,rgb))
    canvas.delete("question")
    r = 14*scale
    canvas.create_oval(x-r,y-r,x+r,y+r,fill=ink("39394F"),outline=ink("AD9FC7"),
                       width=max(1,scale),tags="question")
    canvas.create_arc(x-r+2*scale,y-r+2*scale,x+r-2*scale,y+r-2*scale,start=57,extent=72,
                      style="arc",outline=ink("756F8D"),width=max(1,scale),tags="question")
    canvas.create_text(x,y,text="?",fill=ink("F1EAFF"),font=("Segoe UI",-round(20*scale),"bold"),
                       tags="question")


def overlay_position(pet, work, size, *, above_first=False, obstacle=None):
    """Place a popup in free work-area space beside the pet, avoiding the question."""
    left, top, right, bottom = pet
    wl, wt, wr, wb = work
    width, height = size
    gap = 8
    if width > wr-wl or height > wb-wt:
        return None
    cx = max(wl, min((left+right-width)//2, wr-width))
    cy = max(wt, min((top+bottom-height)//2, wb-height))
    sides = [(left-width-gap, cy), (right+gap, cy)]
    if wr-right > left-wl:
        sides.reverse()
    vertical = [(cx, top-height-gap), (cx, bottom+gap)]
    candidates = [vertical[0], *sides, vertical[1]] if above_first else [*sides, vertical[1], vertical[0]]
    for x, y in candidates:
        if not (wl <= x <= wr-width and wt <= y <= wb-height):
            continue
        if obstacle:
            ol, ot, oright, ob = obstacle
            if x < oright+gap and x+width > ol-gap and y < ob+gap and y+height > ot-gap:
                continue
        return x, y
    return None


def quota_tooltip_text(status, now=None, language="zh"):
    now = time.time() if now is None else now
    rows = []
    en = language == "en"
    for key, label in (("five_hour", "5h" if en else "5 小时"), ("weekly", "Weekly" if en else "每周")):
        if key == "five_hour" and status.get("plan_type") == "pro" and status.get(key) is None:
            continue
        remaining = status.get(key)
        if key == "five_hour" and remaining is None and status.get("weekly") is not None:
            rows.append(f"{label}  " + ("Unavailable" if en else "未提供"))
            continue
        if key == "weekly" and status.get("weekly_unlimited") is True:
            rows.append(f"{label}  ∞  " + ("Unlimited" if en else "无限"))
            continue
        reset = status.get(key + "_reset")
        percent = reset_text = "—"
        if type(reset) in (int, float) and math.isfinite(reset):
            if reset <= now:
                remaining = None
            else:
                try:
                    reset_text = datetime.fromtimestamp(reset).strftime("%m-%d %H:%M")
                except (OSError, OverflowError, ValueError):
                    pass
        if type(remaining) in (int, float) and math.isfinite(remaining) and 0 <= remaining <= 100:
            percent = f"{remaining:g}%"
        rows.append(f"{label}  {percent}  ·  {'Reset' if en else '重置'} {reset_text}")
    return "\n".join(rows)


def quota_box(parent, theme="dark"):
    from type_b.pearl import COLORS
    c = COLORS.get(theme,COLORS["dark"])
    bg, border = c["bg-panel"],c["border-strong"]
    fg, secondary = c["text-primary"],c["text-secondary"]
    channels = c["accent-5h"],c["accent-wk"]
    scale = round(parent.winfo_fpixels("1i"))/96
    parent.configure(bg=border,padx=1,pady=1)
    box = tk.Frame(parent,bg=bg,padx=round(13*scale),pady=round(8*scale))
    box.pack()
    rows = []
    for i,color in enumerate(channels):
        cells = []
        for j,ink in enumerate((fg,color,secondary)):
            label = tk.Label(box,bg=bg,fg=ink,
                             font=("Segoe UI" if j==1 else "Microsoft YaHei UI",12 if j==1 else 9,
                                   "bold" if j==1 else "normal"),
                             anchor="w" if j==0 else "e",padx=0,pady=0,bd=0)
            label.grid(row=2*i,column=j,sticky="ew",
                       padx=round(12*scale) if j==1 else 0,pady=round(3*scale))
            cells.append(label)
        track=tk.Frame(box,bg=c["bg-active"],height=max(2,round(2*scale)),width=round(220*scale))
        track.grid(row=2*i+1,column=0,columnspan=3,sticky="ew",pady=(0,round(3*scale)))
        cells[1].bar=tk.Frame(track,bg=color)
        cells[1].inks=color,c["accent-rose"]
        rows.append(cells)
    return rows


def update_quota(rows, text):
    lines = text.splitlines()
    if len(lines) == 1:
        rows[0][1].bar.master.grid_remove()
        for cell in rows[0]:
            cell.grid_remove()
        rows = rows[1:]
    for cells,line in zip(rows,lines):
        name,_,detail = line.partition("  ")
        amount,_,reset = detail.partition("  ·  ")
        if amount.startswith("∞  "):
            amount,_,reset = amount.partition("  ")
        meter=cells[1]
        meter.bar.master.grid()
        value=float(amount[:-1]) if amount.endswith("%") else None
        ink=meter.inks[int(value is not None and value<=10)]
        meter.configure(fg=ink)
        meter.bar.configure(bg=ink)
        meter.bar.place(relwidth=(value or 0)/100,relheight=1)
        for cell,value in zip(cells,(name,amount,reset)):
            cell.grid()
            cell.configure(text=value)

