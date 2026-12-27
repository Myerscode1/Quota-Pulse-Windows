"""Native-pixel comparison stage. Space plays the sleep, wake and turn checks."""
import argparse
import ctypes
import time
import tkinter as tk

from type_b import art, motion, sprites


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zoom", type=int, choices=(1,2), default=1)
    parser.add_argument("--theme", choices=("dark","light"), default="dark")
    args = parser.parse_args()
    z = args.zoom
    ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    root.title(f"Quota Pulse Art Review - {args.theme} {z*100}%")
    bg, fg = ("#171b25","#f3f0ea") if args.theme=="dark" else ("#faf9ff","#252338")
    cfg = art.read()
    painter = sprites.Painter(False)
    animator = motion.Motion(cfg)
    cases = [("idle",0),("sleep",0),("sleep",1),("magic",0),("sleep",2),("sleep",3),
             ("left",0),("right",0),("pending",0)]
    top = 40
    tiles = []
    for i,(action,frame) in enumerate(cases):
        view = tk.Canvas(root,width=sprites.W*z,height=(top+sprites.H+3)*z,
                         bg=bg,highlightthickness=0)
        view.grid(row=i//3,column=i%3)
        view.create_text(7*z,8*z,text=f"{action}-{frame+1:02}   {z*100}%",anchor="w",
                         font=("Segoe UI",-10*z),fill=fg)
        tile = view.create_image(0,top*z,anchor="nw")
        tiles.append((view,tile))

    def paint(index,pose):
        view,tile = tiles[index]
        photo = tk.PhotoImage(data=sprites.preview_png(painter.frame(pose)),format="png")
        view.sprite = photo.zoom(z) if z>1 else photo
        view.itemconfigure(tile,image=view.sprite)

    def still():
        for i,(action,frame) in enumerate(cases):
            paint(i,motion.Pose(action,frame))
            tiles[i][0].itemconfigure(1,text=f"{action}-{frame+1:02}   {z*100}%")

    timer = None
    def play(event=None):
        nonlocal timer
        if timer:
            root.after_cancel(timer)
        start = time.monotonic()
        def tick():
            nonlocal timer
            now = time.monotonic()
            t = now-start
            if t>=9:
                timer = None
                still()
                return
            action = ("sleep" if t<4.5 else "idle" if t<5.5 else "right" if t<6.8
                      else "left" if t<8 else "idle")
            pose = animator.sample(action,now,velocity={"right":200,"left":-200}.get(action,0))
            paint(8,pose)
            tiles[8][0].itemconfigure(1,text=f"{pose.action}   {t:.2f} s")
            timer = root.after(motion.INTERVAL,tick)
        tick()

    still()
    def reload_tuning():
        nonlocal cfg
        tuning = art.updated(cfg)
        if tuning != cfg:
            cfg = animator.config = tuning
            still()
        root.after(1000,reload_tuning)

    root.after(1000,reload_tuning)
    root.bind("<space>",play)
    root.mainloop()


if __name__=="__main__":
    main()
