"""Native workspace controls. One keyboard stop per segmented selector."""
import time
import tkinter as tk
from tkinter import font


def mix(a,b,f):
    return "#"+"".join(f"{round(int(a[i:i+2],16)*(1-f)+int(b[i:i+2],16)*f):02x}" for i in (1,3,5))


def capsule(c,x,y,w,h,fill):
    r=min(w,h)/2
    c.create_polygon(x+r,y,x+w-r,y,x+w,y,x+w,y+r,x+w,y+h-r,x+w,y+h,
                     x+w-r,y+h,x+r,y+h,x,y+h,x,y+h-r,x,y+r,x,y,
                     smooth=True,splinesteps=18,fill=fill,outline="")


class Tabs(tk.Canvas):
    """Sliding highlight, arrow-key selection and optional live counts."""
    def __init__(self,parent,app,items,value,select,*,compact=False):
        self.app,self.items,self.value,self.select=app,items,value,select
        s=app.s
        self.face=font.Font(root=parent,family="Microsoft YaHei UI",size=9)
        self.var_width=s(16 if compact else 28)
        self.height=s(30 if compact else 35)
        self.hover=None
        self.timer=None
        self.pos=None
        super().__init__(parent,bg=parent["bg"],bd=0,highlightthickness=0,
                         height=self.height,takefocus=True,cursor="hand2")
        self.set_items(items)
        self.bind("<Configure>",self.paint)
        self.bind("<Motion>",self.move)
        self.bind("<Leave>",lambda e:self.move(None))
        self.bind("<Button-1>",self.click)
        self.bind("<Right>",lambda e:self.step(1))
        self.bind("<Left>",lambda e:self.step(-1))
        self.bind("<FocusIn>",self.paint)
        self.bind("<FocusOut>",self.paint)
        self.bind("<Destroy>",self.stop)

    def set_items(self,items):
        self.items=items
        self.configure(width=sum(self.face.measure(t)+self.var_width for _,t in items)+6)
        self.paint()

    def stop(self,event=None):
        if self.timer is not None:
            self.after_cancel(self.timer)
            self.timer=None

    def regions(self):
        sizes=[self.face.measure(t)+self.var_width for _,t in self.items]
        width=self.winfo_width()
        ratio=(width-6)/sum(sizes) if width>6 else 1
        x=3
        for size in sizes:
            yield x,round(size*ratio)
            x+=size*ratio

    def paint(self,event=None):
        self.delete("all")
        a=self.app
        h=self.height
        w=self.winfo_width()
        if w<7:
            return
        bg=mix(self["bg"],a.text,.055)
        capsule(self,0,0,w,h,bg)
        spans=list(self.regions())
        selected=next((i for i,(key,_) in enumerate(self.items) if key==self.value),0)
        if self.timer is None or self.pos is None:
            self.pos=spans[selected]
        x,width=self.pos
        capsule(self,x,3,width,h-6,mix(a.surface,a.lav,.28 if self.focus_get() is self else .15))
        for i,(_,title) in enumerate(self.items):
            x,width=spans[i]
            ink=a.lav if i==selected else a.text if i==self.hover else a.muted
            self.create_text(x+width/2,h/2,text=title,font=self.face,fill=ink)

    def move(self,event):
        index=None if event is None else self.at(event.x)
        if self.hover!=index:
            self.hover=index
            self.paint()

    def at(self,x):
        return next((i for i,(left,width) in enumerate(self.regions()) if x<left+width),len(self.items)-1)

    def step(self,delta):
        idx=next((i for i,(k,_) in enumerate(self.items) if k==self.value),0)
        self.pick((idx+delta)%len(self.items))
        return "break"

    def click(self,event):
        self.focus_set()
        self.pick(self.at(event.x))

    def pick(self,i):
        key=self.items[i][0]
        if self.value==key:
            return
        self.stop()
        start=self.pos
        self.value=key
        began=time.monotonic()
        def frame():
            t=min(1,(time.monotonic()-began)/.22)
            target=list(self.regions())[i]
            self.pos=tuple(b+(a-b)*(1-t)**3 for a,b in zip(start,target))
            self.timer=self.after(16,frame) if t<1 else None
            self.paint()
        if start and not self.app.prefs.get("reduced"):
            frame()
        else:
            self.paint()
        self.select(key)


def track(parent,app,accent,height=9):
    """Fractional segments preserve the exact percentage, including zero."""
    s=app.s
    canvas=tk.Canvas(parent,width=1,height=s(height),bg=parent["bg"],bd=0,highlightthickness=0)
    def paint(event=None):
        w=canvas.winfo_width()
        if w<10:
            return
        canvas.delete("all")
        n=max(10,round(w/s(7)))
        end=w*(canvas.reading or 0)/100
        muted=mix(parent["bg"],app.text,.12)
        for i in range(n):
            x=round(i*w/n)
            right=round((i+1)*w/n)-s(2)
            canvas.create_rectangle(x,0,right,s(height),fill=muted,outline="")
            if end>x:
                canvas.create_rectangle(x,0,min(right,end),s(height),fill=accent,outline="")
    def update(value):
        if value!=canvas.reading:
            canvas.reading=value
            paint()
    canvas.reading=None
    canvas.bind("<Configure>",paint)
    canvas.update_level=update
    return canvas
