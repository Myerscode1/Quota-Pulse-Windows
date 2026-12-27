"""Shared colours, planet-orbit mark and desktop shortcut surface."""
import ctypes
import json
from pathlib import Path
import tkinter as tk
from types import SimpleNamespace

COLORS = json.loads(Path(__file__).with_name("round3.json").read_text(encoding="utf-8"))


BRAND = Path(__file__).with_name("brand")
SIZES = json.loads((BRAND / "sizes.json").read_text(encoding="utf-8"))
APP_ID = "Myerscode1.QuotaPulse"


def set_app_id():
    """Match the installed shortcuts before Tk creates any windows."""
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)


def set_window_icon(root):
    """Give the taskbar an explicit window icon, independent of the live status mark."""
    base = BRAND.parent.parent
    for icon in (base / "QuotaPulse.ico", base / "packaging" / "QuotaPulse.ico"):
        if icon.is_file():
            try:
                root.iconbitmap(str(icon))
                return
            except tk.TclError:
                pass
    root.iconphoto(False, *(brand_photo(root, "dark", "normal", n) for n in (64, 48, 32, 24, 16)))


def brand_photo(master, theme, state, size):
    """One transparent bitmap per size/state per Tk interpreter."""
    root = master._root()
    n = min(SIZES, key=lambda width: abs(width-size))
    theme = "light" if theme == "light" else "dark"
    state = state if state in ("active", "low") else "normal"
    key = theme, state, n
    if not hasattr(root, "_brand_photos"):
        root._brand_photos = {}
    if key not in root._brand_photos:
        strip = tk.PhotoImage(master=root, file=str(BRAND / f"{theme}-{state}.png"))
        x = sum(SIZES[:SIZES.index(n)])
        photo = tk.PhotoImage(master=root, width=n, height=n)
        root.tk.call(str(photo), "copy", str(strip), "-from", x, 0, x+n, n)
        root._brand_photos[key] = photo
    return root._brand_photos[key]


def update_mark(mark, state):
    photo = brand_photo(mark, mark.theme, state, mark.size)
    mark.itemconfigure("orbit", image=photo)


def identity_mark(parent, app):
    size = app.s(24)
    mark = tk.Canvas(parent,width=size,height=size,bg=parent["bg"],bd=0,highlightthickness=0)
    mark.theme = app.prefs.get("theme","dark")
    mark.size = size
    mark.create_image(size//2,size//2,tags="orbit")
    update_mark(mark, getattr(app,"logo_state","normal"))
    app.brand_widget = mark
    return mark


def high_contrast():
    info = (ctypes.c_uint32 * 4)()
    info[0] = ctypes.sizeof(info)
    return bool(ctypes.windll.user32.SystemParametersInfoW(0x42, info[0], info, 0) and info[1]&1)


class Shortcuts(tk.Toplevel):
    """Render the existing command model, including disabled and conditional rows."""
    def __init__(self, root, menu, options, logo="normal", *, ignore_index=None):
        super().__init__(root)
        self.withdraw()
        self.overrideredirect(True)
        self.attributes("-topmost",True)
        self.menu = menu
        self.scale = round(root.winfo_fpixels("1i"))/96
        s = self.s
        c = self.colors = COLORS[options["theme"]]
        self.configure(bg=c["border-strong"],padx=1,pady=1)
        bg = c["bg-panel"]
        body = tk.Frame(self,bg=bg,padx=s(6),pady=s(6))
        body.pack(fill="both",expand=True)
        heading = tk.Frame(body,bg=bg)
        heading.pack(fill="x",padx=s(9),pady=(s(5),s(8)))
        self.brand = identity_mark(heading, SimpleNamespace(s=s,prefs=options,logo_state=logo))
        self.brand.pack(side="left")
        tk.Label(heading,text="StellaQuota",font=("Segoe UI",10,"bold"),bg=bg,
                 fg=c["text-primary"]).pack(side="left",padx=s(6))
        tk.Label(heading,text="ESC",font=("Consolas",8),bg=bg,
                 fg=c["text-muted"]).pack(side="right")
        self.rows = {}
        self.selected = None
        self.armed = None
        end = menu.index("end")
        for index in range(end+1):
            if menu.type(index)=="separator":
                tk.Frame(body,bg=c["border-strong"],height=1).pack(fill="x",padx=s(9),pady=s(5))
                continue
            enabled = menu.entrycget(index,"state")!="disabled"
            fg = c["accent-rose" if index==end else "text-primary" if enabled else "text-muted"]
            row = tk.Frame(body,bg=bg,cursor="hand2" if enabled else "",padx=s(10),pady=s(8))
            row.pack(fill="x")
            if index == ignore_index:
                glyph = "\ue73e"
            else:
                glyph = "\ue7e8" if index==end else ("\ue708","\ue7f4","\ued1a","\ue777")[index]
            icon = tk.Label(row,bg=bg,fg=c["accent-wk"] if enabled and index!=end else fg,
                            font=("Segoe MDL2 Assets",11),text=glyph)
            icon.pack(side="left",padx=(0,s(10)))
            title = tk.Label(row,text=menu.entrycget(index,"label"),bg=bg,fg=fg,anchor="w",
                             font=("Microsoft YaHei UI",10),padx=0)
            title.pack(side="left",padx=(0,s(18)))
            if index==0 and options["focus"]:
                tk.Label(row,bg=bg,fg=c["accent-wk"],text="✓").pack(side="right")
            if enabled:
                self.rows[index]=row
                for w in (row,*row.winfo_children()):
                    w.bind("<Enter>",lambda e,i=index:self.select(i))
                    w.bind("<ButtonPress-1>",lambda e,i=index:self.arm(i))
                    w.bind("<ButtonRelease-1>",lambda e,i=index:self.release(e,i))
        self.bind("<Escape>",self.dismiss)
        self.bind("<Up>",lambda e:self.step(-1))
        self.bind("<Down>",lambda e:self.step(1))
        self.bind("<Return>",lambda e:self.invoke(self.selected))
        self.bind("<space>",lambda e:self.invoke(self.selected))
        self.bind("<ButtonPress>",self.outside)
        self.bind("<FocusOut>",lambda e:self.after_idle(self.check_focus))
        self.bind("<Unmap>",lambda e:self.release_grab() if e.widget is self else None)

    def s(self,n):
        return round(n*self.scale)

    def arm(self,i):
        self.armed=i
        self.select(i)

    def release(self,event,i):
        armed,self.armed=self.armed,None
        if armed==i:
            row=self.rows[i]
            x,y=event.x_root-row.winfo_rootx(),event.y_root-row.winfo_rooty()
            if 0<=x<row.winfo_width() and 0<=y<row.winfo_height():
                self.invoke(i)

    def select(self,index):
        self.selected=index
        for i,row in self.rows.items():
            color = self.colors["bg-hover" if i==index else "bg-panel"]
            for w in (row,*row.winfo_children()):
                w.configure(bg=color)

    def step(self,delta):
        keys=list(self.rows)
        start=keys.index(self.selected) if self.selected in keys else (-1 if delta>0 else 0)
        self.select(keys[(start+delta)%len(keys)])

    def outside(self,event):
        x,y=event.x_root-self.winfo_rootx(),event.y_root-self.winfo_rooty()
        if not (0<=x<self.winfo_width() and 0<=y<self.winfo_height()):
            self.dismiss()

    def check_focus(self):
        if self.winfo_exists() and self.focus_displayof() is not self:
            self.dismiss()

    def invoke(self,index):
        if index in self.rows:
            self.dismiss()
            self.menu.invoke(index)

    def release_grab(self):
        if self.grab_current() is self:
            self.grab_release()

    def dismiss(self,event=None):
        self.release_grab()
        self.destroy()

    def post(self,x,y):
        from type_b import layer, monitors
        self.update_idletasks()
        w,h=self.winfo_reqwidth(),self.winfo_reqheight()
        area=monitors.at(x,y).work
        x,y=monitors.clamp(area,x if x+w<=area.right else x-w,
                           y if y+h<=area.bottom else y-h,w,h)
        layer.place_popup(self,x,y,self.s(10))
        self.deiconify()
        self.update_idletasks()
        self.grab_set()
        self.focus_force()
