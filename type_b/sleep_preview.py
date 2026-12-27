"""Compare the existing idle and sleep artwork at native size on two backgrounds."""
import argparse
import os
import tkinter as tk

from type_b import motion, sprites


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scale", type=float, help="Review the legacy atlas at the specified scale")
    parser.add_argument("--trace", action="store_true", help="Log sleep and wake anchors")
    args = parser.parse_args()
    if args.trace:
        os.environ["QUOTA_PULSE_SLEEP_TRACE"] = "1"
    painter = sprites.Painter(False, legacy_scale=args.scale)
    root = tk.Tk()
    root.title("StellaQuota · 白龙睡眠" if args.scale is None else f"StellaQuota · 旧版睡眠打样 ×{args.scale:g}")
    reference = motion.Pose("idle")
    poses = [reference] + [motion.Pose("sleep", i) for i in range(4)]
    photos = [tk.PhotoImage(data=sprites.preview_png(painter.frame(p))) for p in poses]
    for column, pose in enumerate(poses):
        tk.Label(root, text=f"{pose.action}-{pose.frame+1:02}").grid(row=0, column=column)
        for row, background in enumerate(("#171b25", "#faf9ff"), 1):
            view = tk.Canvas(root, width=sprites.W, height=sprites.H, bg=background,
                             highlightthickness=0)
            view.grid(row=row, column=column)
            view.create_image(0, 0, anchor="nw", image=photos[column])
            # Only mark the margins so edge inspection remains unobstructed.
            for x in (0, sprites.W-8):
                view.create_line(x, sprites.SLEEP_BASE, x+8, sprites.SLEEP_BASE, fill="#808080")

    def wake():
        for pose in poses[1:]:
            painter.frame(pose)
            painter.frame(reference)

    if os.environ.get("QUOTA_PULSE_SLEEP_TRACE") == "1":
        tk.Button(root, text="记录四帧 → idle-01 锚点差值", command=wake).grid(row=3, columnspan=5)
    root.mainloop()


if __name__ == "__main__":
    main()
