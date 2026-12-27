"""Decode the approved full-canvas cels for both the desktop and the Tk preview."""
import ctypes as c
import json
from functools import lru_cache
from math import cos, pi, sin, sqrt
from pathlib import Path
import struct
import zlib
import os
from zipfile import ZipFile
from type_b import art, motion

W, H = 192, 208
COUNTS = dict(idle=3, magic=1, pending=1, sleep=4,
              left=motion.FLIGHT_FRAMES, right=motion.FLIGHT_FRAMES, turn=1)
LEGACY_COUNTS = dict(idle=6, magic=6, left=8, right=8, sleep=4)
MOTION = Path(__file__).resolve().parents[1] / "motion"
PEARL = MOTION / "pearl-dragon"
FLIGHT_PATCH_X = {"left":78, "right":34}
FLIGHT_PATCH_Y, FLIGHT_PATCH_W, FLIGHT_PATCH_H = 56, 88, 112
AIR_X = {"left":82, "right":6}
AIR_Y, AIR_W, AIR_H = 60, 108, 128
AIR_COUNT = motion.AIR_MAX-motion.AIR_MIN+1
LIMB_COUNT = motion.LIMB_STEPS*2+1
ARM_ANCHOR = {"left":(36,121),"right":(119,116)}
ARGB, PARGB = 0x26200A, 0xE200B
SLEEP_SCALE = art.read().sleep_scale
SLEEP_BASE = H - 7


class _BitmapData(c.Structure):
    _fields_ = [("width", c.c_uint), ("height", c.c_uint), ("stride", c.c_int),
                ("format", c.c_int), ("pixels", c.c_void_p), ("reserved", c.c_size_t)]


def frames(name, premultiplied=True):
    """Read PNGs 1:1. Each direction has its own drawing and occlusion of the rose."""
    files = [PEARL / ("turn.png" if name == "turn" else f"{name}-{index:02}.png")
             for index in range(1, COUNTS[name]+1)]
    return _read_pngs(files, H, premultiplied)


def _read_pngs(files, height, premultiplied, width=W):
    gdip = c.WinDLL("gdiplus")
    token = c.c_void_p()
    if gdip.GdiplusStartup(c.byref(token), (c.c_uint32 * 8)(1), None):
        raise OSError("GDI+ startup failed")
    try:
        result = []
        for path in files:
            bitmap = c.c_void_p()
            if gdip.GdipCreateBitmapFromFile(str(path), c.byref(bitmap)):
                raise OSError(f"Cannot open sprite: {path}")
            try:
                data = _BitmapData()
                fmt = PARGB if premultiplied else ARGB
                if gdip.GdipBitmapLockBits(bitmap, None, 1, fmt, c.byref(data)):
                    raise OSError(f"Cannot read sprite: {path}")
                try:
                    if (data.width, data.height, data.stride) != (width, height, width*4):
                        raise ValueError(f"Unexpected sprite size: {path}")
                    result.append(c.string_at(data.pixels, width*height*4))
                finally:
                    gdip.GdipBitmapUnlockBits(bitmap, c.byref(data))
            finally:
                gdip.GdipDisposeImage(bitmap)
        return result
    finally:
        gdip.GdiplusShutdown(token)


# Each breathing tile contains a full pose followed by two registered eye bands.
EYE_Y, EYE_ROWS = 66, 24
GAZE_X, GAZE_Y, GAZE_W = 64, 70, 64
CURSOR_EYES = (70,73,52,18)
# Crown, screen-left and screen-right locks, packed vertically.
HAIR_W = 40
HAIR_REGIONS = ((77, 0, 24), (21, 56, 60), (132, 56, 60))
WING_W = 48
WING_REGIONS = ((17, 94, 46), (127, 94, 46))
YAWN_MOUTH = (88,83,16,16)
PET_FACE = (64,70,64,26)
SLEEP_HANDS = (72,102,48,32)
HAND_PHASES = 12
TAIL_X, TAIL_Y, TAIL_W, TAIL_H = 112, 140, 78, 60
HOVER_TIP = (148,154,42,40)
STANCE_X, STANCE_Y, STANCE_W, STANCE_H = 68, 151, 49, 54
ORB_X, ORB_Y, ORB_SIZE = 64, 76, 64
MAGIC_HEAD = (32,0,128,110)
MAGIC_HANDS = (56,94,80,46)
MAGIC_EYES = (64,68,64,24)
FLOW_W = 48
FLOW_REGIONS = ((72,0,24),(17,56,84),(127,56,84))
NOTICE_HEIGHT = 112
WAIT_EYES = (60,67,66,26)
WAIT_GRIP = (65,102,62,34)
BUBBLE_X, BUBBLE_Y, BUBBLE_W, BUBBLE_H = 140, 4, 48, 56


def _settled(start, end, index, frames):
    t = min(1., index/frames)
    return round(start+(end-start)*t*t*(3-2*t))


def _bubble_frames(original, premultiplied):
    """Retain the original Windows hit target inside the open orbit."""
    frames = _strip_frames("pending-bubble.png", BUBBLE_W, BUBBLE_H,
                           motion.NOTICE_HOLD+motion.BUBBLE_FRAMES, premultiplied)
    # Alpha zero passes clicks through a layered window. Give only the
    # old bubble's footprint a minimum of one unit, never a rectangular pad.
    hit = []
    for y in range(7,58):
        start = (y*W+BUBBLE_X)*4
        for x,a in enumerate(original[start+3:start+BUBBLE_W*4:4]):
            if a:
                hit.append(((y-BUBBLE_Y)*BUBBLE_W+x)*4+3)
    for frame in frames:
        out = bytearray(frame)
        for i in hit:
            if not out[i]:
                out[i] = 1
        yield bytes(out)


def _with_bubble(out, patch):
    # The horn can just enter the left margin in the first few frames.
    # Preserve its antialiased edge before writing the adjacent bubble.
    stride = BUBBLE_W*4
    overlap = 10*4
    for y in range(BUBBLE_H):
        start = ((BUBBLE_Y+y)*W+BUBBLE_X)*4
        row = y*stride
        for x in range(0,overlap,4):
            if patch[row+x+3] > out[start+x+3]:
                out[start+x:start+x+4] = patch[row+x:row+x+4]
        out[start+overlap:start+stride] = patch[row+overlap:row+stride]
    return bytes(out)


def _gaze_frames(premultiplied):
    steps = motion.GAZE_STEPS
    rows = motion.BREATH_FRAMES * len(steps) * EYE_ROWS
    atlas, = _read_pngs([PEARL / "idle-gaze.png"], rows, premultiplied, GAZE_W)
    size = GAZE_W * EYE_ROWS * 4
    return {(i // len(steps), steps[i % len(steps)]): atlas[i*size:(i+1)*size]
            for i in range(motion.BREATH_FRAMES * len(steps))}


def _patch_frames(name, width, regions, count, premultiplied):
    rows = sum(h for _, _, h in regions) * count
    atlas, = _read_pngs([PEARL / name], rows, premultiplied, width)
    tiles = []
    pos = 0
    for _ in range(count):
        patches = []
        for x, y, h in regions:
            end = pos + h * width * 4
            patches.append((atlas[pos:end], x, y))
            pos = end
        tiles.append(patches)
    return tiles


def _strip_frames(name, width, height, count, premultiplied):
    atlas, = _read_pngs([PEARL / name], height * count, premultiplied, width)
    size = width * height * 4
    return [atlas[i:i+size] for i in range(0, len(atlas), size)]


@lru_cache(maxsize=1)
def _quota_archive():
    # Read only the requested entry. Keep one directory and file handle
    # per process, without expanding the standing and docked strips.
    return ZipFile(PEARL / "quota-poses.zip")


@lru_cache(maxsize=4)
def _quota_key(name, mode):
    return _quota_archive().read(f"{name}/{mode}/0")


@lru_cache(maxsize=6)
def _quota_frame(name, mode, index):
    # The offline packer records exact BGRA differences against one
    # standing key or the matching grip. No previous frame is required.
    from type_b.peek import STEPS
    if name in ("left", "right"):
        grips = peek_frames(name) if mode else peek_frames(name, False)
        base = grips[index % (STEPS+5)]
    else:
        base = _quota_key(name, mode)
        if index == 0:
            return base
    delta = _quota_archive().read(f"{name}/{mode}/{index}")
    if len(delta) != len(base):
        raise ValueError("Unexpected quota frame size")
    return (int.from_bytes(base, "little") ^ int.from_bytes(delta, "little")).to_bytes(len(base), "little")


class _EmptyStrip:
    def __init__(self, side, premultiplied):
        from type_b.peek import STEPS
        if side not in ("idle", "left", "right"):
            raise ValueError(side)
        self.side = side
        self.mode = int(premultiplied)
        self.count = 48 if side == "idle" else STEPS+5

    def __len__(self):
        return self.count

    def __getitem__(self, index):
        if not 0 <= index < self.count:
            raise IndexError(index)
        return _quota_frame("empty" if self.side=="idle" else self.side, self.mode, index)


@lru_cache(maxsize=6)
def exhausted_frames(side="idle", premultiplied=True):
    return _EmptyStrip(side, premultiplied)


def online_edge(side, index, stage):
    return _quota_frame(side, "online", stage*len(peek_frames(side))+index)


@lru_cache(maxsize=1)
def notice_frames():
    return _strip_frames("soft-notice.png", W, H, 90, True)


@lru_cache(maxsize=2)
def _magic_tails(premultiplied):
    return _strip_frames("magic-tail.png", TAIL_W, TAIL_H, motion.ORB_FRAMES, premultiplied)


@lru_cache(maxsize=2)
def peek_frames(side, premultiplied=True):
    from type_b.peek import STEPS
    if side not in ("left", "right"):
        raise ValueError(side)
    return _strip_frames(f"peek-{side}.png", W, H, STEPS+1+4, premultiplied)


@lru_cache(maxsize=3)
def _clip_page(name, page, count):
    return _strip_frames(f"{name}-{page}.png", W, H, count, True)


def clip(name, frame, total):
    from type_b.peek import PAGE
    if not 0 <= frame < total:
        raise ValueError((name, frame))
    page, index = divmod(frame, PAGE)
    return _clip_page(name, page, min(PAGE, total-page*PAGE))[index]


def peek_cast(side, frame):
    from type_b.peek import HOLD, LIFT, ORIGINAL_LIFT, SEQUENCE
    if side not in ("left", "right") or not 0 <= frame < SEQUENCE+HOLD:
        raise ValueError((side, frame))
    if frame < LIFT:
        return clip(f"pickup-slow-{side}", frame, LIFT)
    # The existing hold and release start after the old 21-frame opening.
    offset = LIFT-ORIGINAL_LIFT
    return clip(f"peek-steady-{side}", frame-offset, SEQUENCE+HOLD-offset)


def _stamp(out, patch, x, y, width, *, inset=0, inset_rows=0):
    # Replace the alpha channel too, clearing the previous silhouette.
    start = (y * W + x) * 4
    width *= 4
    for row in range(len(patch) // width):
        pos = start + row * W * 4
        skip = inset*4 if row < inset_rows else 0
        out[pos+skip:pos+width] = patch[row*width+skip:(row+1)*width]


def _with_tail(out, tail):
    # Leave the moving sleeve and both shoes untouched.
    _stamp(out, tail, TAIL_X, TAIL_Y, TAIL_W, inset=16, inset_rows=9)
    return bytes(out)


def failure_frame(index, pose):
    frame = clip("result-failure", index, 240)
    # The last displayed phase includes the grace period. Follow it back to
    # rest before the baked droop starts, without blending two silhouettes.
    if index < 24 and pose is not None and pose.action == "magic":
        # The two waves have different recovery lengths. Neutral holds are
        # ticks 0–10 and 71–74. Don't stop on the rebound at tick 64.
        target = 10 if pose.orb < 32 else 71 if pose.orb < 96 else motion.ORB_FRAMES
        tick = _settled(pose.orb, target, index, 24) % motion.ORB_FRAMES
        tail = _magic_tails(True)[tick]
        return _with_tail(bytearray(frame), tail)
    return frame


def _rotate_body(body, matrix, premultiplied, layers=(), *, height_scale=1., width_scale=1., shear=0.):
    """Composite foreground layers, optionally applying a subpixel transform."""
    gdip = c.windll.gdiplus
    token, src, dest, graphics = (c.c_void_p() for _ in range(4))
    # Only a layered drawing needs a private, writable source.
    if layers:
        body = (c.c_ubyte*len(body)).from_buffer(body)
    fmt = PARGB if premultiplied else ARGB
    def call(name,*args):
        if getattr(gdip,name)(*args):
            raise OSError(name)
    call("GdiplusStartup",c.byref(token),(c.c_uint32*8)(1),None)
    try:
        call("GdipCreateBitmapFromScan0", W,H,W*4,fmt,body,c.byref(src))
        if layers:
            call("GdipGetImageGraphicsContext",src,c.byref(graphics))
            for data,x,y,w,h in layers:
                patch = c.c_void_p()
                call("GdipCreateBitmapFromScan0",w,h,w*4,fmt,data,c.byref(patch))
                try:
                    call("GdipDrawImageRectI",graphics,patch,x,y,w,h)
                finally:
                    gdip.GdipDisposeImage(patch)
            gdip.GdipDeleteGraphics(graphics)
            graphics = c.c_void_p()
        if matrix is None:
            return bytes(body)
        a, b, tx, ty = matrix
        points = (c.c_float * 6)(tx,ty,tx+a*W*width_scale,ty+b*W*width_scale,
                                 tx-b*H*height_scale+shear*H,ty+a*H*height_scale)
        out = bytearray(W*H*4)
        buf = (c.c_ubyte*len(out)).from_buffer(out)
        call("GdipCreateBitmapFromScan0", W,H,W*4,fmt,buf,c.byref(dest))
        call("GdipGetImageGraphicsContext",dest,c.byref(graphics))
        call("GdipSetCompositingMode",graphics,1)
        # Regular bicubic keeps the signed subpixel offsets on the last
        # three return frames. GDI+ mode 7 reverses them near identity.
        call("GdipSetInterpolationMode",graphics,4)
        call("GdipSetPixelOffsetMode",graphics,4)
        call("GdipDrawImagePointsRect",graphics,src,points,3,
             c.c_float(0),c.c_float(0),c.c_float(W),c.c_float(H),2,None,None,None)
    finally:
        if graphics:
            gdip.GdipDeleteGraphics(graphics)
        for bitmap in (dest,src):
            if bitmap:
                gdip.GdipDisposeImage(bitmap)
        gdip.GdiplusShutdown(token)
    return out


def _draw_back(body, poke, premultiplied):
    # Hinge the shoulders above the hips. The transform is exactly the
    # identity along the hem, so the legs and trailing plume stay planted.
    if not poke.recoil:
        return body
    hem = 159
    lean = .051*poke.side*poke.recoil
    tuck = .031*poke.recoil
    out = _rotate_body(body,(1.,0.,hem*lean,hem*tuck),premultiplied,
                       height_scale=1-tuck,shear=-lean)
    out[hem*W*4:] = body[hem*W*4:]
    return bytes(out)


def _shift_weight(body, matrix, legs, premultiplied):
    """Carry the composed upper layers around the hip, then set the feet."""
    out = _rotate_body(body,matrix,premultiplied)
    _stamp(out, legs, STANCE_X, STANCE_Y, STANCE_W)
    return bytes(out)


def _breathing_frames(premultiplied):
    rows = H + 2 * EYE_ROWS
    atlas, = _read_pngs([PEARL / "idle-breath.png"], rows * motion.BREATH_FRAMES, premultiplied)
    body_size, band_size = H * W * 4, EYE_ROWS * W * 4
    tiles = []
    for start in range(0, len(atlas), rows * W * 4):
        eyes = start + body_size
        tiles.append((atlas[start:eyes], atlas[eyes:eyes+band_size],
                      atlas[eyes+band_size:eyes+2*band_size]))
    return tiles


def hit_sprite(pixels, point):
    """Exclude the status badge, empty canvas and faint antialiasing fringe."""
    if point is None:
        return False
    x,y = point
    return 0<=x<W and 0<=y<H and pixels[4*(int(y)*W+int(x))+3]>=32


def bounds(pixels, width=W, threshold=128):
    """Visible bounds in x, y, width, height form."""
    rows = []
    alpha = pixels[3::4]
    for start in range(0, len(alpha), width):
        row = alpha[start:start+width]
        visible = [i for i, a in enumerate(row) if a >= threshold]
        if visible:
            rows.append((start//width, visible[0], visible[-1]))
    left = min(row[1] for row in rows)
    return left, rows[0][0], max(row[2] for row in rows)-left+1, rows[-1][0]-rows[0][0]+1


def place(pixels, width, base):
    height = len(pixels)//(4*width)
    x, y, w, h = bounds(pixels, width)
    dx = (W-w)//2 - x
    dy = base - (y+h)
    # Check the soft silhouette before cropping near-transparent atlas padding.
    x, y, w, h = bounds(pixels, width, 8)
    if x+dx < 0 or y+dy < 0 or x+dx+w > W or y+dy+h > H:
        raise ValueError("Art parameters clip the silhouette")
    canvas = bytearray(W*H*4)
    left, right = max(0, -dx), min(width, W-dx)
    for row in range(max(0, -dy), min(height, H-dy)):
        start = ((row+dy)*W + left+dx)*4
        canvas[start:start+(right-left)*4] = pixels[(row*width+left)*4:(row*width+right)*4]
    return bytes(canvas)


def grade(pixels, name, config, premultiplied):
    out = bytearray(pixels)
    for i in range(0,len(out),4):
        b,g,r,a = out[i:i+4]
        if not a:
            continue
        lum = .2126*r + .7152*g + .0722*b
        if name == "sleep":
            weight = config.sleep_desaturate * (1-abs(2*lum/255-1))
            # Target purple (both red and blue above green). Protect deep ink,
            # near-white highlights and low-coverage antialiasing.
            purple = min(1, max(0, (min(r,b)-g-6)/24))
            tone = max(0, min(1, (lum-55)/120, (236-lum)/32))
            coverage = max(0, min(1, (a-64)/160))
            weight += (1-weight)*config.sleep_purple_trim*purple*tone*tone*coverage
            rgb = [v + (lum-v)*weight for v in (b,g,r)]
        else:
            lift = config.right_ink_lift * max(0,185-lum)
            rgb = [min(255,v+lift) for v in (b,g,r)]
        scale = a/255 if premultiplied else 1
        out[i:i+3] = bytes(round(v*scale) for v in rgb)
    return bytes(out)


def legacy_frames(name, premultiplied=True, sleep_scale=None, config=None):
    """Original calibration sheets, only for reproducing the earlier art review."""
    config = config or art.read()
    sleep_scale = config.sleep_scale if sleep_scale is None else sleep_scale
    gdip = c.WinDLL("gdiplus")
    token, sheet, bitmap, graphics = (c.c_void_p() for _ in range(4))
    def call(fn, *args):
        status = getattr(gdip, fn)(*args)
        if status:
            raise OSError(f"{fn}: GDI+ status {status} ({name})")
    startup = (c.c_uint32 * 8)(1)
    call("GdiplusStartup", c.byref(token), startup, None)
    try:
        call("GdipCreateBitmapFromFile", str(MOTION / f"{name}.png"), c.byref(sheet))
        width, height = c.c_uint(), c.c_uint()
        call("GdipGetImageWidth", sheet, c.byref(width))
        call("GdipGetImageHeight", sheet, c.byref(height))
        sleep = name == "sleep"
        cell = width.value // 2 if sleep else W
        if (width.value, height.value) != ((1254, 1254) if sleep else (W*LEGACY_COUNTS[name], H)):
            raise ValueError(f"Unexpected sprite sheet size: {name}")
        if sleep and not 0.9 <= sleep_scale <= 1.25:
            raise ValueError("Sleep scale must be between 0.90 and 1.25")
        bw, bh = (round(W*sleep_scale),)*2 if sleep else (W, H)
        pixels = (c.c_ubyte * (bw*bh*4))()
        graded = name in ("right","sleep")
        call("GdipCreateBitmapFromScan0", bw, bh, bw*4, PARGB if premultiplied and not graded else ARGB,
             pixels, c.byref(bitmap))
        call("GdipGetImageGraphicsContext", bitmap, c.byref(graphics))
        call("GdipSetCompositingMode", graphics, 1)
        # Locked 1:1 reference sheets retain their original sampler.
        call("GdipSetInterpolationMode", graphics, 5 if name in ("idle","magic") else 7)
        call("GdipSetPixelOffsetMode", graphics, 4)
        result = []
        for i in range(LEGACY_COUNTS[name]):
            call("GdipGraphicsClear", graphics, 0)
            x, y = (i%2*cell, i//2*cell) if sleep else (i*W, 0)
            call("GdipDrawImageRectRectI", graphics, sheet, 0, 0,
                 bw, bh, x, y, cell, cell if sleep else H,
                 2, None, None, None)
            call("GdipFlush", graphics, 1)
            frame = bytes(pixels)
            if sleep or name in ("left","right"):
                frame = place(frame, bw, config.sleep_base if sleep else config.flight_base)
            result.append(grade(frame,name,config,premultiplied) if graded else frame)
        return result
    finally:
        if graphics:
            gdip.GdipDeleteGraphics(graphics)
        for image in (bitmap, sheet):
            if image:
                gdip.GdipDisposeImage(image)
        gdip.GdiplusShutdown(token)


def preview_png(bgra, width=W, height=H):
    """Tk preview uses straight RGBA, unlike the layered desktop surface."""
    def chunk(tag, payload):
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag+payload))
    rgba = bytearray(bgra)
    rgba[::4], rgba[2::4] = bgra[2::4], bgra[::4]
    rows = b"".join(b"\0" + rgba[i:i+width*4] for i in range(0,len(rgba),width*4))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width,height,8,6,0,0,0))
            + chunk(b"IDAT", zlib.compress(rows, 2)) + chunk(b"IEND", b""))


def thumbnail(frame, size, background=0xff202331):
    """Bicubic cover with a shared inset and optional ARGB matte."""
    gdip = c.WinDLL("gdiplus")
    token, src, dest, graphics = (c.c_void_p() for _ in range(4))
    buf = (c.c_ubyte*len(frame)).from_buffer_copy(frame)
    output = (c.c_ubyte*(size*size*4))()
    def call(name,*args):
        if getattr(gdip,name)(*args):
            raise OSError(name)
    call("GdiplusStartup",c.byref(token),(c.c_uint32*8)(1),None)
    try:
        call("GdipCreateBitmapFromScan0",W,H,W*4,ARGB,buf,c.byref(src))
        call("GdipCreateBitmapFromScan0",size,size,size*4,ARGB,output,c.byref(dest))
        call("GdipGetImageGraphicsContext",dest,c.byref(graphics))
        call("GdipGraphicsClear",graphics,c.c_uint32(background))
        call("GdipSetInterpolationMode",graphics,7)
        call("GdipSetPixelOffsetMode",graphics,4)
        x,y,w,h = bounds(frame,threshold=8)
        scale = size*.86/max(w,h)
        dw,dh = round(w*scale), round(h*scale)
        call("GdipDrawImageRectRectI",graphics,src,(size-dw)//2,(size-dh)//2,dw,dh,x,y,w,h,2,None,None,None)
        call("GdipFlush",graphics,1)
        return preview_png(bytes(output),size,size)
    finally:
        if graphics:
            gdip.GdipDeleteGraphics(graphics)
        for bitmap in (dest,src):
            if bitmap:
                gdip.GdipDisposeImage(bitmap)
        gdip.GdiplusShutdown(token)


def _with_orb(frame, patch):
    out = bytearray(frame)
    _stamp(out, patch, ORB_X, ORB_Y, ORB_SIZE)
    return bytes(out)


def dissolve(old, new, mix, premultiplied):
    if mix in (0,8):
        return new if mix else old
    if premultiplied:
        # Complementary rounding keeps each byte sum <= 255 (no carry).
        a = old.translate(bytes((v*(8-mix)+3)//8 for v in range(256)))
        b = new.translate(bytes((v*mix+4)//8 for v in range(256)))
        return (int.from_bytes(a,"little")+int.from_bytes(b,"little")).to_bytes(len(a),"little")
    out = bytearray(len(old))
    for i in range(0,len(out),4):
        a, b = old[i+3]*(8-mix), new[i+3]*mix
        total = a+b
        if total:
            for ch in range(3):
                out[i+ch] = (a*old[i+ch]+b*new[i+ch]+total//2)//total
            out[i+3] = (total+4)//8
    return bytes(out)


def glints(base, event, step, premultiplied):
    out = bytearray(base)
    t = step/12
    color = {"warn": (170,175,245), "recharge": (215,232,155), "celebrate": (252,202,220)}[event]
    radius = 22*(1-t if event=="recharge" else t)
    opacity = round(190*sin(t*3.14159))
    for angle in (.4,2.4,4.5):
        x,y = round(153+radius*cos(angle)), round(49+radius*sin(angle))
        for dx,dy in ((0,0),(-1,0),(1,0),(0,-1),(0,1)):
            i = ((y+dy)*W+x+dx)*4
            # Place glints in the free margin, never paint over the character.
            if not base[i+3]:
                out[i:i+4] = bytes([round(v*opacity/255) if premultiplied else v for v in color]+[opacity])
    return bytes(out)


class Painter:
    """Sample single original pixels so the palette and alpha stay intact."""
    def __init__(self, premultiplied=True, *, legacy_scale=None):
        self.premultiplied = premultiplied
        self.breathing = None
        if legacy_scale is None:
            self.original = {name: frames(name, premultiplied) for name in COUNTS if name!="sleep"}
            self.breathing = _breathing_frames(premultiplied)
            self.takeoffs = _strip_frames("takeoff.png", W, H,
                                          len(motion.FLIGHT)*(motion.TAKEOFF_FRAMES-motion.TAKEOFF_PUSH),
                                          premultiplied)
            self.turns = _strip_frames("flight-turn.png",W,H,2*(2*motion.TURN_FRONT+1),premultiplied)
            self.approach = _strip_frames("landing.png",W,H,
                                         3*(motion.LANDING_REACH-motion.LANDING_FRONT),premultiplied)
            self.limbs = _strip_frames("drag-limbs.png",64,40,4*LIMB_COUNT,premultiplied)
            self.flight_wings = _strip_frames("flight-ink.png", FLIGHT_PATCH_W, FLIGHT_PATCH_H,
                                              len(motion.FLIGHT)*motion.CRUISE_FRAMES, premultiplied)
            self.flight_layers = [_strip_frames("flight-"+name+".png", AIR_W, AIR_H,
                                                len(motion.FLIGHT)*AIR_COUNT,premultiplied)
                                  for name in ("locks","hem","plume")]
            self.casting = _strip_frames("cast-start.png", W, H,
                                         motion.CAST_FRAMES-1-motion.CAST_DRAW_START, premultiplied)
            self.releasing = _strip_frames("cast-end.png", W, H,
                                           motion.RELEASE_FRAMES-1-motion.RELEASE_DRAW_START,
                                           premultiplied)
            self.noticing = _strip_frames("pending-look.png", W, NOTICE_HEIGHT,
                                          motion.NOTICE_HOLD-motion.NOTICE_DRAW_START+1,
                                          premultiplied)
            self.nods = _strip_frames("pending-nod.png", W, NOTICE_HEIGHT,
                                      motion.NOD_FRAMES-1-motion.NOD_DRAW_START, premultiplied)
            self.wait_eyes = _strip_frames("pending-eyes.png", *WAIT_EYES[2:], 6, premultiplied)
            self.wait_grip = _strip_frames("pending-grip.png", *WAIT_GRIP[2:],
                                           motion.WAIT_GRIP_FRAMES, premultiplied)
            self.wait_wings = _patch_frames("pending-wings.png", WING_W, WING_REGIONS,
                                            motion.WAIT_WING_FRAMES, premultiplied)
            self.wait_tails = _strip_frames("pending-tail.png", TAIL_W, TAIL_H,
                                            motion.WAIT_TAIL_FRAMES, premultiplied)
            self.bubbles = tuple(_bubble_frames(self.original["pending"][0],premultiplied))
            lead = motion.CAST_FRAMES-1-motion.ORB_CAST_START
            patches = _strip_frames("magic-orb.png", ORB_SIZE, ORB_SIZE,
                                    motion.ORB_FRAMES+lead, premultiplied)
            self.orbs = patches[:motion.ORB_FRAMES]
            self.magic_heads = _strip_frames("magic-breath.png", *MAGIC_HEAD[2:],
                                             motion.MAGIC_BREATH_FRAMES, premultiplied)
            self.magic_hands = _strip_frames("magic-hold.png", *MAGIC_HANDS[2:],
                                             motion.ORB_FRAMES, premultiplied)
            self.magic_eyes = _strip_frames("magic-eyes.png", *MAGIC_EYES[2:],
                                            3*motion.ORB_FRAMES, premultiplied)
            self.magic_flow = _patch_frames("magic-flow.png",FLOW_W,FLOW_REGIONS,
                                            motion.ORB_FRAMES,premultiplied)
            self.magic_tails = _magic_tails(premultiplied)
            for i, patch in enumerate(patches[motion.ORB_FRAMES:]):
                index = motion.ORB_CAST_START-motion.CAST_DRAW_START+i
                self.casting[index] = _with_orb(self.casting[index],patch)
            self.gazes = _gaze_frames(premultiplied)
            cursor = _strip_frames("approach-eyes.png",*CURSOR_EYES[2:],
                                   motion.BREATH_FRAMES*len(motion.CURSOR_EYES),premultiplied)
            self.cursor_eyes = dict(zip(((i,x,y) for i in range(motion.BREATH_FRAMES)
                                         for x,y in motion.CURSOR_EYES),cursor))
            self.heavy_lids = _strip_frames("drowsy-eyes.png",GAZE_W,EYE_ROWS,
                                            motion.BREATH_FRAMES*motion.DROWSY_LIDS,premultiplied)
            self.poke_faces = _strip_frames("poke-face.png",*PET_FACE[2:],
                                            motion.BREATH_FRAMES*2*motion.POKE_FRAMES,premultiplied)
            self.pet_faces = _strip_frames("pet-smile.png",*PET_FACE[2:],
                                           motion.BREATH_FRAMES*8,premultiplied)
            self.yawn_mouth = _strip_frames("yawn-mouth.png",*YAWN_MOUTH[2:],
                                            motion.BREATH_FRAMES*12,premultiplied)
            self.yawn_wings = _patch_frames("yawn-wings.png",WING_W,WING_REGIONS,41,premultiplied)
            self.hair = _patch_frames("idle-hair.png", HAIR_W, HAIR_REGIONS,
                                      motion.HAIR_FRAMES, premultiplied)
            self.wings = _patch_frames("idle-wings.png", WING_W, WING_REGIONS,
                                       len(motion.STRETCH_STARTS)*motion.STRETCH_FRAMES,
                                       premultiplied)
            self.tails = _strip_frames("idle-tail.png", TAIL_W, TAIL_H,
                                       motion.TAIL_FRAMES, premultiplied)
            # Each packed row stores two consecutive half-width scanlines.
            self.hover_tips = _strip_frames("hover-tip.png",HOVER_TIP[2]*2,HOVER_TIP[3]//2,
                                            motion.TAIL_FRAMES*len(motion.HOVER_TIPS),premultiplied)
            self.stance = json.loads((PEARL / "idle-stance.json").read_text(encoding="utf-8"))
            if len(self.stance) != motion.SHIFT_STEPS * 2 + 1:
                raise ValueError("Unexpected stance length")
            self.legs = _strip_frames("idle-stance.png", STANCE_W, STANCE_H,
                                      len(self.stance), premultiplied)
            # Landing, reduced motion and previews all start from the same
            # resting plume. Keep the approved source PNGs intact.
            for action in ("idle", "magic", "pending"):
                self.original[action] = [_with_tail(bytearray(frame), self.tails[0])
                                         for frame in self.original[action]]
            # The sleep card and reduced motion use the same closed-eyed
            # standing pose as the desktop. The old lying cels stay on disk.
            self.sleep_flow = _patch_frames("sleep-flow.png",FLOW_W,FLOW_REGIONS,
                                            motion.HAIR_FRAMES,premultiplied)
            self.sleep_tails = _strip_frames("sleep-tail.png",TAIL_W,TAIL_H,
                                             motion.HAIR_FRAMES,premultiplied)
            self.sleep_hands = _strip_frames("sleep-hands.png",*SLEEP_HANDS[2:],
                (motion.SLEEP_HAND_STEPS-1)*HAND_PHASES+motion.BREATH_FRAMES,premultiplied)
            self.sleep_marks = _strip_frames("sleep-marks.png",40,52,
                                              motion.SLEEP_MARK_FRAMES,premultiplied)
            self.original["sleep"] = [self._render(motion.standing_sleep(t)._replace(sleep_mark=None))
                                      for t in (0,1.5,3,4.5)]
            # The cover and reduced-motion mode share the settled star.
            self.original["magic"][0] = _with_orb(self.original["magic"][0],self.orbs[0])
            # Clear the baked grey sphere for the card and reduced motion.
            static = bytearray(self.original["pending"][0])
            _stamp(static,bytes(BUBBLE_W*51*4),BUBBLE_X,7,BUBBLE_W)
            self.original["pending"][0] = _with_bubble(static,self.bubbles[motion.NOTICE_HOLD])
        else:
            self.original = {name: legacy_frames(name, premultiplied, legacy_scale)
                             for name in ("sleep", "idle")}
        sleep_scale = 1.0 if legacy_scale is None else legacy_scale
        # Keep only the latest composite for long, layered animations.
        layered = lru_cache(maxsize=1)(self._render)
        actions = lru_cache(maxsize=48)(self._render)
        def sample(pose):
            if (pose.action in ("empty-enter", "empty", "online")
                    or pose.breath is not None or pose.tail is not None or pose.cast is not None
                    or pose.orb or pose.notice is not None and pose.source is not None):
                return layered(pose)
            return actions(pose)
        self.cached = self.frame = sample
        if os.environ.get("QUOTA_PULSE_SLEEP_TRACE") == "1":
            cached = self.frame
            previous = None
            self.sleep_anchor = None
            def traced(pose):
                nonlocal previous
                pixels = cached(pose)
                if previous is None or previous[0] != pose:
                    waking = pose.source is not None and pose.source.action == "sleep"
                    if pose.action == "sleep":
                        rect = bounds(pixels)
                        self.sleep_anchor = (rect[0]+rect[2]/2,rect[1]+rect[3])
                    if pose.action == "sleep" or waking or getattr(self,"sleep_anchor",None):
                        rect = bounds(pixels)
                        x,y,w,h = rect
                        anchor = (x+w/2, y+h)
                        origin = previous[1] if pose.action=="sleep" and previous else self.sleep_anchor
                        delta = (anchor[0]-origin[0],anchor[1]-origin[1]) if origin else None
                        event = "%s -> %s" % (previous[0].action if previous else "start", pose.action)
                        message = f"{event} frame={pose.frame+1} mix={pose.mix}/8 sleep_scale={sleep_scale} rect={rect} anchor={anchor} delta={delta}"
                        c.windll.kernel32.OutputDebugStringW("StellaQuota: "+message)
                        import sys
                        if sys.stderr:
                            print(message, file=sys.stderr)
                        if pose.action!="sleep" and not waking:
                            self.sleep_anchor = None
                    else:
                        anchor = None
                    previous = pose, anchor
                return pixels
            self.frame = traced

    def _cast(self, source, index):
        if index == 0:
            return self.cached(source)
        if index == motion.CAST_FRAMES-1:
            return self.cached(motion.magic_pose(motion.CAST_FRAMES/motion.CAST_FPS))

        if index < motion.CAST_DRAW_START:
            # Settle the actual breath and finish an interrupted blink before
            # looking down. The loose locks stay registered to the skull.
            beat = source.breath
            end = 0 if beat < motion.BREATH_FRAMES//2 else motion.BREATH_FRAMES
            beat = _settled(beat, end, index, motion.CAST_DRAW_START)
            hair = ((source.hair or 0)-source.breath+beat) % motion.HAIR_FRAMES
            base = motion.Pose("idle", frame=max(0,source.frame-index),
                               gaze=_settled(source.gaze,0,index,2), breath=beat%motion.BREATH_FRAMES,
                               tracking=source.tracking.settle(index/4) if source.tracking else None,
                               hover=source.hover.settle(index/4) if source.hover else None,
                               pet=source.pet.settle(index/4) if source.pet else None,
                               poke=source.poke.settle(index/4) if source.poke else None,
                               hair=hair,drowsy=source.drowsy.recovering(index/4) if source.drowsy else None)
            out = bytearray(self.cached(base))
        else:
            out = bytearray(self.casting[index-motion.CAST_DRAW_START])

        return self._settle_idle(out,source,index)

    def _settle_idle(self, out, source, index):
        # Use the existing wing and plume drawings until their folds reach
        # rest. Each tail sweep crosses neutral twice, at different speeds.
        if source.wings is not None and index < 12:
            cycle, wing = divmod(source.wings, motion.STRETCH_FRAMES)
            last = motion.STRETCH_FRAMES-1
            wing = _settled(wing, 0 if wing < 21 else last, index, 12)
            for patch, x, y in self.wings[cycle*motion.STRETCH_FRAMES+wing]:
                _stamp(out, patch, x, y, WING_W)
        tail = source.tail or 0
        neutral = min(motion.TAIL_REST, key=lambda i:abs(i-tail))
        step = _settled(tail,neutral,index,15) if index < 15 else 0
        body = self._idle_tail(out,step%motion.TAIL_FRAMES,source.hover.settle(index/4) if source.hover else None)
        if source.stance is not None:
            end = 0 if source.stance <= motion.SHIFT_STEPS else 2*motion.SHIFT_STEPS
            step = _settled(source.stance,end,index,16)
            if step != end:
                return _shift_weight(body,self.stance[step],self.legs[step],self.premultiplied)
        return body

    def _magic(self, pose, *, flow=True):
        # All secondary joints are driven by the already sampled orb tick.
        # The protected eye and hand patches always remain in front.
        out = bytearray(self.original["magic"][0])
        _stamp(out,self.magic_heads[pose.breath],*MAGIC_HEAD[:3])
        if flow:
            for patch,x,y in self.magic_flow[pose.orb]:
                _stamp(out,patch,x,y,FLOW_W)
        _stamp(out,self.magic_hands[pose.orb],*MAGIC_HANDS[:3])
        _stamp(out,self.magic_eyes[3*pose.orb+pose.frame],*MAGIC_EYES[:3])
        return _with_tail(out,self.magic_tails[pose.orb]) if flow else bytes(out)

    def _release(self, source, index):
        if index == 0:
            return self.cached(source)
        if index == motion.RELEASE_FRAMES-1:
            # Rejoin the live idle clock before the one-shot expires.
            t = index/motion.RELEASE_FPS
            tick = int(t*motion.BREATH_FRAMES/motion.BREATH_SECONDS)
            return self.cached(motion.Pose("idle",breath=tick,hair=tick,
                                           tail=int(t*motion.TAIL_FRAMES/motion.TAIL_SECONDS)))
        # Fold from whichever side of the current breath is closer to rest.
        # The wing roots and plume take longer than the cupped hands.
        period = motion.MAGIC_BREATH_FRAMES
        cycle, phase = divmod(source.orb,period)
        def settle(frames, turn, low=0, high=period):
            target = low if phase < turn else high
            step = _settled(phase,target,index,frames)
            return (cycle*period+step) % motion.ORB_FRAMES

        first = motion.RELEASE_DRAW_START
        if index < first:
            tick = settle(first,30)
            lid = max(0,source.frame-index)
            body = motion.Pose("magic", frame=lid, breath=tick%period, orb=tick)
            out = bytearray(self._magic(body))
            # Stop on a downcast gaze instead of looking up at the seam
            # between breaths and immediately looking down again.
            eyes = settle(first,30,7,54)
            _stamp(out,self.magic_eyes[3*eyes+lid],*MAGIC_EYES[:3])
        else:
            out = bytearray(self.releasing[index-first])
        if index < 17:
            wing = settle(17,24)
            left,top,width,_ = MAGIC_HANDS
            for patch,x,y in self.magic_flow[wing]:
                if not y:
                    continue  # The crown has already settled with the skull.
                # Only the outer wing strips, behind the moving elbows.
                begin,end = (x,left) if x<left else (left+width,x+FLOW_W)
                n = (end-begin)*4
                for row in range(top-y,len(patch)//(4*FLOW_W)):
                    start = (row*FLOW_W+begin-x)*4
                    dest = ((row+y)*W+begin)*4
                    out[dest:dest+n] = patch[start:start+n]
        if index < 20:
            return _with_tail(out,self.magic_tails[settle(20,32)])
        idle_tick = index*motion.TAIL_FRAMES/(motion.RELEASE_FPS*motion.TAIL_SECONDS)
        return _with_tail(out,self.tails[round(int(idle_tick)*min(1.,(index-20)/8))])

    def _held_face(self, body, index, head):
        if index < motion.NOTICE_DRAW_START:
            return body
        nodding = head is not None
        if head is None:
            head = self.noticing[index-motion.NOTICE_DRAW_START]
        # The spread wing tips sit higher than the resting ones. End the
        # side locks above them and carry only the chin down to the collar.
        stride = 4*W
        body[:88*stride] = head[:88*stride]
        for y in range(88,101):
            row = y*stride
            if y < 94:
                line = slice(row,row+stride)
                body[line] = dissolve(body[line],head[line],94-y,self.premultiplied)
            inset = min(70,49+2*(y-88))
            region = slice(row+inset*4,row+(W-inset)*4)
            # Feather the collar into the live violet reflection, above
            # the top of the crystal. Let the nod travel two pixels lower.
            amount = min(8,(101-y)*(3 if nodding else 2)-1)
            body[region] = dissolve(body[region],head[region],amount,self.premultiplied)
        return body

    def _look_up(self, body, index):
        if index < motion.NOTICE_DRAW_START:
            return body
        head = self.noticing[index-motion.NOTICE_DRAW_START]
        # Keep the orb and hands in front, with both loose curls reaching
        # the shoulders on either side. Include the whole moving jaw.
        seam = W*4*94
        body[:seam] = head[:seam]
        # Keep unfolding wing edges intact until they are back at rest.
        inset = max(0,9-index)*5
        for y in range(94,NOTICE_HEIGHT):
            row = y*W*4
            # Narrow the patch as it approaches the wing roots.
            edge = min(56,28+inset+max(0,y-101))
            a,b = row+edge*4, row+(W-edge)*4
            if y < 101:
                body[a:b] = head[a:b]
            else:
                body[a:row+60*4] = head[a:row+60*4]
                body[row+132*4:b] = head[row+132*4:b]
        return body

    def _notice_body(self, old, index):
        first = motion.NOTICE_DRAW_START
        if old and index == 0:
            return self.cached(old)
        if old and (old.release is not None or old.action == "magic" and old.cast is None):
            # Continue from the current wrist height. The top of the ball is
            # below the chin, so looking up needn't wait for it to fade.
            # Keep the first glints at real speed, then catch up before
            # the question settles. The last wrist pose eases into the grip.
            u = min(1., index/22)
            start = old.release or 0
            stage = start + round((motion.RELEASE_FRAMES-1-start)*u*(1+u-u*u))
            if stage < motion.RELEASE_FRAMES-1:
                body = self._release(old.source if old.release is not None else old,stage)
                return self._look_up(bytearray(body),index)
            old = None

        # If interrupted during pickup, close the palms from the last
        # visible opening while the stance keeps settling toward neutral.
        cast, base = (old.cast,old.source) if old and old.cast is not None else (0,old)
        hand = max(0,cast-round(index*(1+min(1.,index/18))))
        closing = hand >= motion.CAST_DRAW_START
        if base and index < first and not closing:
            return self._cast(base,index)
        out = bytearray(self.casting[hand-motion.CAST_DRAW_START] if closing
                        else self.breathing[0][0])
        if closing:
            self._look_up(out,index)
        elif index >= first:
            head = self.noticing[index-first]
            out[:len(head)] = head
        if base:
            return self._settle_idle(out,base,cast+index)
        return _with_tail(out,self.tails[0])

    def prompt_over_landing(self, pixels, elapsed):
        return _with_bubble(bytearray(pixels), self.bubbles[motion.bubble_index(elapsed)])

    def _notice(self, pose, *, head=None, fading=0, bubble_from=None):
        if pose.held_orb is not None:
            # Animate the waiting face over the actual casting torso, never
            # stamp the clasped gloves or a second set of wings over it.
            tick = (pose.held_orb + fading*motion.ORB_FPS//motion.NOTICE_FPS) % motion.ORB_FRAMES
            body = motion.Pose("magic",orb=tick,breath=tick%motion.MAGIC_BREATH_FRAMES)
            if pose.source and pose.source.cast is not None and pose.source.cast+pose.notice < motion.CAST_FRAMES:
                body = pose.source._replace(cast=pose.source.cast+pose.notice)
            if pose.source and not pose.notice:
                body = pose.source
            out = self._held_face(bytearray(self.cached(body)),pose.notice,head)
        else:
            out = bytearray(self._notice_body(pose.source,pose.notice))
            if head is not None:
                out[:len(head)] = head
        if pose.frame or pose.gaze:
            # Apply before compression so the eyelashes stay on the tilted face.
            index = pose.frame-1 if pose.frame else 3+pose.gaze-1
            _stamp(out,self.wait_eyes[index],*WAIT_EYES[:3])
        if pose.grip is not None:
            _stamp(out,self.wait_grip[pose.grip],*WAIT_GRIP[:3])
        if pose.wings is not None:
            for patch,x,y in self.wait_wings[pose.wings]:
                _stamp(out,patch,x,y,WING_W)
        if pose.tail is not None:
            out = bytearray(_with_tail(out,self.wait_tails[pose.tail]))
        if pose.compression:
            out = bytearray(self._transform(out,pose))
        if pose.stance is not None:
            out = bytearray(_shift_weight(bytes(out), self.stance[pose.stance],
                                          self.legs[pose.stance], self.premultiplied))
        # The bubble has its own clock, independent of body compression.
        if fading >= 16:
            return bytes(out)
        origin = bubble_from or pose
        patch = self.bubbles[origin.notice+origin.bubble]
        if fading:
            patch = self._fade_question(patch,fading)
        return _with_bubble(out,patch)

    def _fade_question(self, patch, index):
        # Fade the orbit, hook and pearl together.
        # Interpolate adjacent rows for a gentle lift on the way out.
        stride = BUBBLE_W*4
        rise = 3.5*(index/16)**2
        y = int(rise)
        rows = bytearray(patch)
        opacity = _settled(255,0,index,16)
        table = bytes(0 if k<=1 else round(k*opacity/255) for k in range(256))
        region = slice(None) if self.premultiplied else slice(3,None,4)
        rows[region] = rows[region].translate(table)
        src = bytes(rows)+bytes(5*stride)
        return dissolve(src[y*stride:y*stride+len(patch)],
                        src[(y+1)*stride:(y+1)*stride+len(patch)],
                        round((rise-y)*8),self.premultiplied)

    def _nod(self, old, index):
        if index == 0:
            return self.cached(old)
        i = index-motion.nod_lead(old)
        if i < 0:
            # A short wait may still be folding the hands over the orb.
            incoming = old._replace(notice=old.notice+3*index)
            return self._notice(incoming,fading=index,bubble_from=old)
        if i >= motion.NOD_FRAMES-1:
            if old.held_orb is not None:
                tick = (old.held_orb + index*motion.ORB_FPS//motion.NOTICE_FPS) % motion.ORB_FRAMES
                return self._magic(motion.Pose("magic",orb=tick,breath=tick%motion.MAGIC_BREATH_FRAMES))
            return self.cached(motion.Pose("idle",breath=0,hair=0,tail=0))

        def settle(step, last, duration):
            if step is None or i >= duration:
                return None
            return _settled(step,0 if step < last/2 else last,i,duration)

        tail = old.tail
        if tail is not None:
            neutral = min((0,48,96),key=lambda k:abs(k-tail))
            tail = _settled(tail,neutral,i,18)%motion.WAIT_TAIL_FRAMES if i<18 else None
        head = self.nods[i-motion.NOD_DRAW_START] if i>=motion.NOD_DRAW_START else None
        body = motion.Pose("pending",notice=motion.NOTICE_HOLD,bubble=old.bubble,held_orb=old.held_orb,
                           frame=max(0,old.frame-i),gaze=max(0,old.gaze-i),
                           grip=settle(old.grip,motion.WAIT_GRIP_FRAMES-1,13),
                           wings=settle(old.wings,motion.WAIT_WING_FRAMES-1,17),
                           tail=tail,stance=settle(old.stance,2*motion.SHIFT_STEPS,21),
                           compression=_settled(old.compression,0,max(0,i-10),12))
        return self._notice(body,head=head,fading=index,bubble_from=old)

    def _takeoff(self, pose):
        i = pose.takeoff
        if i >= motion.TAKEOFF_PUSH:
            count = motion.TAKEOFF_FRAMES-motion.TAKEOFF_PUSH
            tile = self.takeoffs[motion.FLIGHT.index(pose.action)*count+i-motion.TAKEOFF_PUSH]
            return self._transform(tile,pose) if pose.lean or pose.lift else tile
        old = pose.source
        if i == 0:
            return self.cached(old)
        # Open from the current stretch, even from the lighter second cycle.
        cycle, wing = divmod(old.wings or 0,motion.STRETCH_FRAMES)
        wing = min(21,wing,round((47-wing)*.8))
        start = round(wing*.59) if cycle else wing
        look = -2 if pose.action == "left" else 2
        body = self.cached(old._replace(frame=max(0,old.frame-i),
                            tracking=old.tracking.settle(i/4) if old.tracking else None,
                            hover=old.hover.settle(i/4) if old.hover else None,
                            pet=old.pet.settle(i/4) if old.pet else None,
                            poke=old.poke.settle(i/4) if old.poke else None,
                            drowsy=old.drowsy.recovering(i/4) if old.drowsy else None,
                            gaze=_settled(old.gaze,look,i,4), wings=_settled(start,21,i,5)))
        # Sink at the knees. The head and chest keep their proportions and
        # the supporting shoe remains planted until the push-off.
        out = bytearray(len(body))
        stride = W*4
        drop = (0,1,3,4,6,5)[i]
        for y in range(drop,H):
            sy = y-round(drop*min(1,max(0,(183-y)/23)))
            out[y*stride:(y+1)*stride] = body[sy*stride:(sy+1)*stride]
        return bytes(out)

    def _cruise(self, pose, matrix=None):
        side = pose.action
        direction = motion.FLIGHT.index(side)
        index = direction*motion.CRUISE_FRAMES + pose.cruise
        body = bytearray(self.original[side][0])
        start = direction*AIR_COUNT-motion.AIR_MIN
        hair,hem,tail = (atlas[start+step] for atlas,step in
                         zip(self.flight_layers,pose.airflow or (0,0,0)))
        _stamp(body,hair,AIR_X[side],AIR_Y,AIR_W)
        if pose.drag:
            # Both patches go under the loose folds and wing. Their fixed
            # edges register with the original shoulder and upper thighs.
            neutral = 2*direction*LIMB_COUNT+motion.LIMB_STEPS
            _stamp(body,self.limbs[neutral+pose.drag.arms],*ARM_ANCHOR[side],64)
            _stamp(body,self.limbs[neutral+LIMB_COUNT+pose.drag.legs],60,168,64)
        # Draw the plume behind the fabric. Keep the wing in front of all
        # three moving layers, including the hair revealed on the upstroke.
        layers = ((tail,AIR_X[side],AIR_Y,AIR_W,AIR_H),
                  (hem,AIR_X[side],AIR_Y,AIR_W,AIR_H),
                  (self.flight_wings[index],FLIGHT_PATCH_X[side],FLIGHT_PATCH_Y,FLIGHT_PATCH_W,FLIGHT_PATCH_H))
        return bytes(_rotate_body(body,matrix or self._flight_matrix(pose),self.premultiplied,layers))

    @staticmethod
    def _flight_matrix(pose):
        # Pivot at the shoulder behind the chest. Lean into motion, then
        # lift the chin on the rebound. Never shear the face or change sides.
        facing = 1 if pose.action == "right" else -1
        phase = motion.flight_phase(pose.cruise)
        pitch = .0057*pose.lean + facing*(.006-.020*sin(phase+.64))
        dx,dy = .30*pose.lean,-pose.lift
        if pose.drag:
            pitch += pose.drag.pitch
            dx += pose.drag.dx
            dy += pose.drag.dy
        a,b = cos(pitch),sin(pitch)
        x,y = 96+facing*6,128
        if pose.drag:
            # At the bottom of a wingbeat a downward swing can use up the
            # last six rows. Reserve two pixels below the extended boot.
            toe = 202 + .36*pose.drag.legs - facing*13*b
            dy = min(dy,H-2-toe)
        return (a,b, x*(1-a)+y*b+dx, y*(1-a)-x*b+dy)

    def _bank(self, bank):
        step,direction,flight = bank
        distance = abs(step)
        if distance <= motion.TURN_FRONT:
            # The drawn front views are independent of the profiles. The
            # horn ornament stays on her left, even on a rapid reversal.
            count = 2*motion.TURN_FRONT+1
            index = (count if direction>0 else 0)+step+motion.TURN_FRONT
            rise = max(0,round(flight.lift*.6))+3-distance
            return self._transform(self.turns[index],motion.Pose("turn",lift=rise))
        sign = 1 if step>0 else -1
        side = "right" if sign>0 else "left"
        closing = (motion.TURN_EDGE-distance)/3
        if flight.takeoff is not None:
            return self._takeoff(flight._replace(action=side))
        # Bring the nose up while braking, then dive into the next stroke.
        # Register the chest closer to the middle as each shoulder comes around.
        profile = flight._replace(action=side,lean=flight.lean*(1-closing))
        a,b,tx,ty = self._flight_matrix(profile)
        angle = direction*.085*closing
        ca,sa = cos(angle),sin(angle)
        x,y = tx-96,ty-128
        # Leave room for the fully extended plume after a very fast drag.
        plume = flight.airflow[2] if flight.airflow else 0
        shift = (8 if sign<0 else -15)*closing**2*(1-.036*max(0,plume-10))
        rise = (4 if sign<0 else 10)*closing
        matrix = (ca*a-sa*b,sa*a+ca*b,96+ca*x-sa*y+shift,128+sa*x+ca*y-rise)
        return self._cruise(profile,matrix)

    def _descend(self, old, i):
        if not i:
            return self.cached(old)
        flight = old.bank.flight if old.bank else old
        step = old.bank.step if old.bank else motion.TURN_EDGE*(1 if old.action=="right" else -1)
        facing = (step>0)-(step<0)
        pushing = flight.takeoff is not None and flight.takeoff < motion.TAKEOFF_PROFILE
        if pushing or abs(step)<motion.TURN_FRONT:
            facing = 0
        if i >= motion.LANDING_FRONT:
            count = motion.LANDING_REACH-motion.LANDING_FRONT
            return self.approach[(1+facing)*count+i-motion.LANDING_FRONT]
        if pushing:
            # A short release during the push never visits a side profile.
            start = max(motion.TAKEOFF_PUSH,flight.takeoff)
            return self._takeoff(flight._replace(takeoff=min(motion.TAKEOFF_PROFILE-1,start+i)))
        if abs(step)<=motion.TURN_FRONT:
            rise = round((9-max(0,flight.lift))*i/4)
            return self._transform(self._bank(old.bank),motion.Pose("turn",lift=rise))
        if flight.takeoff is not None:
            side = "right" if facing>0 else "left"
            index = max(motion.TAKEOFF_PROFILE,flight.takeoff-i)
            return self._takeoff(flight._replace(action=side,takeoff=index))
        if flight.cruise is None:
            # Reduced motion may have been switched off on mouse-up.
            return self._transform(self.cached(old),motion.Pose("turn",lift=3*i))
        # Continue the current wingbeat as the shoulders pull back. Keep the
        # visible heading, which may differ from the drag target mid-turn.
        amount = i/motion.LANDING_FRONT
        step = facing*max(3,abs(step)-i)
        air = tuple(round(a*(1-amount)) for a in flight.airflow)
        drag = flight.drag
        if drag:
            drag = motion.DragPose(*(x*(1-amount) for x in drag[:3]),
                                   *(round(x*(1-amount)) for x in drag[3:]))
        flight = flight._replace(cruise=(flight.cruise+i)%motion.CRUISE_FRAMES,
                                 airflow=air,drag=drag,lift=flight.lift*(1-amount)+9*amount)
        return self._bank(motion.Bank(step,-facing,flight))

    def _touchdown(self, pose):
        body = self.cached(pose._replace(touchdown=None,compression=0))
        j = pose.touchdown-motion.LANDING_REACH
        trailing = (5,4,2,1)[j] if j < 4 else 0
        return self._bend_knees(body,pose.compression,j<2,trailing)

    @staticmethod
    def _bend_knees(body,drop,airborne=False,trailing=0):
        if not drop and not trailing:
            return body
        # Let the knees take the weight. Keep the head, face and hands
        # together, and hold the soles in place throughout the rebound.
        stride = W*4
        out = bytearray(len(body))
        for y in range(H):
            weight = 1 if airborne else min(1,max(0,(191-y)/32))
            sy = y-round(drop*weight)
            if 0 <= sy < H:
                out[y*stride:(y+1)*stride] = body[sy*stride:(sy+1)*stride]
            if trailing and y>=174:
                # Lift just the free boot. The edge ends in the transparent
                # gap between the shoe and the skirt.
                offset = round(trailing*min(1,(y-174)/11))
                start = y*stride+96*4
                src = (sy+offset)*stride+96*4
                out[start:start+13*4] = body[src:src+13*4] if sy+offset<H else bytes(13*4)
        return bytes(out)

    def _sleepy_wings(self, pose):
        # An idle stretch may already be midway through either cycle.
        # Let the wider span lead until the relaxed wing catches up.
        stage = pose.drowsy.stretch if pose.drowsy else 0
        if pose.wings is None:
            return self.yawn_wings[stage-1] if stage else ()
        if stage:
            cycle,i = divmod(pose.wings,motion.STRETCH_FRAMES)
            idle = min(i/18,1.,max(0.,(46-i)/23))
            sweep = min(stage,42-stage)
            if 1.44*motion._ease(sweep,1,19) >= motion._ease(idle,0,1)*(.59 if cycle else 1):
                return self.yawn_wings[stage-1]
        return self.wings[pose.wings]

    def _wake_edges(self, body, edge):
        # Keep one head, torso and pair of hands. Only the loose edges
        # change rigs here, before the first inhale starts.
        out = bytearray(body)
        patches = [*self.sleep_flow[edge.phase],
                   (self.sleep_tails[edge.phase],TAIL_X,TAIL_Y)]
        for patch,x,y in patches:
            width = TAIL_W if y==TAIL_Y else FLOW_W
            if edge.weight<8:
                start = (y*W+x)*4
                rows = len(patch)//(4*width)
                base = b"".join(body[i:i+width*4] for i in range(start,start+rows*W*4,W*4))
                patch = dissolve(base,patch,edge.weight,self.premultiplied)
            _stamp(out,patch,x,y,width,inset=16,inset_rows=9 if y==TAIL_Y else 0)
        return bytes(out)

    def _sleepy_head(self, body, look, breath):
        # Pivot at the choker so the crown leans while the chin stays put.
        amount = look.dip/motion.DROWSY_DIP
        lean = look.tilt/motion.YAWN_TILT
        angle = -.025*amount - .12*lean
        return self._place_head(body,breath,angle,1-.024*amount,3.1*amount,curls=bool(lean))

    def _idle_tail(self,out,phase,hover):
        body = _with_tail(out,self.tails[phase])
        if not hover or not hover.tip:
            return body
        index = motion.HOVER_TIPS.index(hover.tip)*motion.TAIL_FRAMES+phase
        _stamp(out,self.hover_tips[index],*HOVER_TIP[:3])
        return bytes(out)

    def _look_at(self,body,look,breath,hover,pet,poke):
        yaw = look.yaw/motion.TURN_STEPS if look else 0.
        pitch = look.pitch/motion.TURN_STEPS if look else 0.
        # Combine the glance and tilt at one neck pivot, without resampling twice.
        angle = .039*yaw + (.0024*hover.tilt if hover else 0.)
        lift = max(-.52,1.38*pitch)
        if pet:
            angle += .068*pet.lean
            yaw += .39*pet.lean
            lift = max(-.52,lift+pet.dip)
        if poke:
            angle += poke.side*(.034*poke.head+.0024*poke.tilt)
            lift = max(-.52,lift+.95*poke.head)
        if not (yaw or angle or lift):
            return body
        return self._place_head(body,breath,angle,1-.011*pitch,lift,yaw)

    def _place_head(self,body,breath,angle,scale,lift,yaw=0.,*,curls=True):
        a,b = cos(angle),sin(angle)
        pivot = 96
        matrix = (a,b,pivot*(1-a+b*scale)+2.1*yaw,pivot*(1-b-a*scale)+lift)
        if yaw:
            # The face turns around the neck. Foreshorten the far cheek
            # and open the near side, meeting along the projected midline.
            sides = []
            for side in (1,-1):
                stretch = .043*yaw*side
                transform = (a,b,matrix[2]-a*pivot*stretch,matrix[3]-b*pivot*stretch)
                sides.append(_rotate_body(body,transform,self.premultiplied,
                                          height_scale=scale,width_scale=1+stretch))
            head = sides[0]
            for y in range(103):
                mid = round(pivot+2.1*yaw+(pivot+lift-y)*b/a)
                begin,end = (y*W+mid)*4,(y+1)*W*4
                head[begin:end] = sides[1][begin:end]
        else:
            head = _rotate_body(body,matrix,self.premultiplied,height_scale=scale)
        # Follow the locks down to the wing roots and narrow the join
        # under the jaw. No displacement of the hands, wings or feet.
        out = bytearray(body)
        seam = 92*W*4
        out[:seam] = head[:seam]
        # Track the delayed neck lift from breath/render.cjs. Follow the
        # underside of the jaw rather than carrying the chest cutout down.
        phase = (breath/motion.BREATH_FRAMES-.036)%1
        u = phase/.4 if phase < .4 else (1-phase)/.6
        jaw = 98.8 - 1.025*(1-cos(pi*u)) + lift
        for y in range(92,round(jaw)+1):
            radius = round(9*sqrt(max(0,jaw+.5-y)))
            radius = max(radius,55-9*(y-92))
            left,right = (y*W+94-radius)*4,(y*W+95+radius)*4
            out[left:right] = head[left:right]
        if curls:
            # Keep each outer curl attached to its wing. Match the head
            # transform at the ear, absorbing the vertical travel by row 98.
            for x,top in ((49,78),(142,82)):
                travel = lift + b*(x-pivot)
                delta = -travel/(98-top)
                tx,ty = matrix[2:]
                curl = (a,b,tx+b*top*delta-2.1*yaw,ty-a*top*delta)
                lock = _rotate_body(body,curl,self.premultiplied,height_scale=scale+delta)
                for y in range(round(top+travel),98):
                    start = (y*W+x-16)*4
                    out[start:start+32*4] = lock[start:start+32*4]
        return bytes(out)

    def _render(self, pose):
        if pose.action == "empty-enter":
            old, i = pose.source, pose.step
            if i == 0:
                return self.cached(old)
            # Let the same joints as the casting pickup come to rest. Close
            # the original lids just before the stunned expression appears.
            n = motion.BREATH_FRAMES
            beat = _settled(old.breath, 0 if old.breath < n//2 else n, i, 15)
            lid = max(0,old.frame-i) if i < 11 else (1 if i < 13 else 2)
            base = motion.Pose("idle", lid, breath=beat%n, gaze=_settled(old.gaze,0,i,6),
                               hair=((old.hair or 0)-old.breath+beat)%motion.HAIR_FRAMES)
            return self._settle_idle(bytearray(self.cached(base)),old,i)
        if pose.action == "empty":
            return exhausted_frames("idle", self.premultiplied)[pose.frame]
        if pose.action == "online":
            return _quota_frame("online", int(self.premultiplied), pose.frame)
        if pose.action=="sleep" and self.breathing is not None and pose.breath is not None:
            body = self._render(pose._replace(action="idle",sleep_mark=None))
            if pose.sleep_mark is None:
                return body
            # Keep the letters in the clear margin beyond the rose.
            out = bytearray(body)
            _stamp(out,self.sleep_marks[pose.sleep_mark],150,4,40)
            return bytes(out)
        if pose.touchdown is not None:
            if pose.touchdown < motion.LANDING_REACH:
                return self._descend(pose.source,pose.touchdown)
            return self._touchdown(pose)
        if pose.bank is not None:
            return self._bank(pose.bank)
        if pose.takeoff is not None:
            return self._takeoff(pose)
        if pose.nod is not None:
            return self._nod(pose.source,pose.nod)
        if pose.notice is not None:
            return self._notice(pose)
        if pose.release is not None:
            return self._release(pose.source,pose.release)
        if pose.cast is not None:
            return self._cast(pose.source,pose.cast)
        if pose.source is not None:
            old = self.cached(pose.source)
            new = self.cached(pose._replace(source=None, mix=8))
            return dissolve(old,new,pose.mix,self.premultiplied)
        if pose.event:
            base = self.cached(pose._replace(event="",step=0))
            return glints(base,pose.event,pose.step,self.premultiplied)
        if pose.cruise is not None:
            return self._cruise(pose)
        if pose.action == "magic" and pose.breath is not None:
            return self._magic(pose)
        if pose.action == "idle" and pose.breath is not None and self.breathing is not None:
            tile = self.breathing[pose.breath]
            out = bytearray(tile[0])
            lid = pose.drowsy.lid if pose.drowsy else pose.pet.lid if pose.pet else 0
            if pose.poke and pose.poke.face:
                strip = 2*pose.breath+int(pose.poke.side<0)
                face = self.poke_faces[strip*motion.POKE_FRAMES+pose.poke.face-1]
                _stamp(out,face,*PET_FACE[:3])
            elif pose.pet and pose.pet.blush:
                face = self.pet_faces[pose.breath*8+pose.pet.blush-1]
                _stamp(out,face,*PET_FACE[:3])
            elif 0 < lid <= motion.DROWSY_LIDS:
                patch = self.heavy_lids[pose.breath*motion.DROWSY_LIDS+lid-1]
                _stamp(out,patch,GAZE_X,GAZE_Y,GAZE_W)
            elif pose.frame or lid:
                start = EYE_Y * W * 4
                out[start:start+EYE_ROWS*W*4] = tile[2 if lid else pose.frame]
            elif pose.tracking and (pose.tracking.x or pose.tracking.y):
                patch = self.cursor_eyes[pose.breath,pose.tracking.x,pose.tracking.y]
                _stamp(out,patch,*CURSOR_EYES[:3])
            elif pose.gaze:
                _stamp(out, self.gazes[pose.breath, pose.gaze], GAZE_X, GAZE_Y, GAZE_W)
            # The blink band spans the full canvas. Restore the locks at its
            # edges after blinking, without crossing into the eye rectangle.
            if pose.drowsy and pose.drowsy.sleeping:
                # Keep the hair behind each wing registered to its bend.
                for patch,x,y in self.sleep_flow[pose.hair]:
                    _stamp(out,patch,x,y,FLOW_W)
                body = _with_tail(out,self.sleep_tails[pose.hair])
            else:
                if pose.hair is not None:
                    for patch,x,y in self.hair[pose.hair]:
                        _stamp(out,patch,x,y,HAIR_W)
                for patch,x,y in self._sleepy_wings(pose):
                    _stamp(out,patch,x,y,WING_W)
                body = self._idle_tail(out,pose.tail or 0,pose.hover)
            edge = pose.drowsy.wake_edge if pose.drowsy else None
            if edge:
                body = self._wake_edges(body,edge)
            if pose.drowsy and pose.drowsy.mouth:
                mouth = self.yawn_mouth[pose.breath*12+pose.drowsy.mouth-1]
                body = _rotate_body(bytearray(body),None,self.premultiplied,[(mouth,*YAWN_MOUTH)])
            if pose.drowsy and (pose.drowsy.dip or pose.drowsy.tilt):
                body = self._sleepy_head(body,pose.drowsy,pose.breath)
            elif pose.pet or pose.poke or (pose.hover and pose.hover.tilt) or (pose.tracking and (pose.tracking.yaw or pose.tracking.pitch)):
                body = self._look_at(body,pose.tracking,pose.breath,pose.hover,pose.pet,pose.poke)
            if pose.poke:
                body = _draw_back(body,pose.poke,self.premultiplied)
            if pose.drowsy and pose.drowsy.hands:
                # Use all breathing phases once the hands come to rest.
                step = pose.drowsy.hands
                phase = pose.breath
                if step < motion.SLEEP_HAND_STEPS:
                    phase = round(phase*HAND_PHASES/motion.BREATH_FRAMES)%HAND_PHASES
                gloves = self.sleep_hands[(step-1)*HAND_PHASES+phase]
                body = _rotate_body(bytearray(body),None,self.premultiplied,[(gloves,*SLEEP_HANDS)])
            if edge and edge.mark is not None:
                # Fade the last visible letters without spawning another Z.
                patch = self.sleep_marks[edge.mark]
                fade = bytes((v*edge.weight+4)//8 for v in range(256))
                if self.premultiplied:
                    patch = patch.translate(fade)
                else:
                    patch = bytearray(patch)
                    patch[3::4] = patch[3::4].translate(fade)
                out = bytearray(body)
                _stamp(out,patch,150,4,40)
                body = bytes(out)
            if pose.stance is None:
                return body
            return _shift_weight(body, self.stance[pose.stance],
                                 self.legs[pose.stance], self.premultiplied)
        source = self.original[pose.action][pose.frame]
        if pose.orb:
            source = _with_orb(source,self.orbs[pose.orb])
        if not (pose.lift or pose.compression or pose.lean):
            return source
        return self._transform(source,pose)

    @staticmethod
    def _transform(source,pose):
        stride = W*4
        output = bytearray(W*H*4)
        for y in range(H):
            # Keep the feet anchored; bend the upper rows gently with velocity.
            sy = H-1 - round((H-1-y-pose.lift)*(H-1)/(H-1-pose.compression))
            if not 0 <= sy < H:
                continue
            shift = round(pose.lean * (H-1-sy)/(H-1))
            start, end = max(0, -shift)*4, min(W, W-shift)*4
            offset = y*stride + shift*4
            output[offset+start:offset+end] = source[sy*stride+start:sy*stride+end]
        return bytes(output)
