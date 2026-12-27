"""Antialiased orbital strokes rendered at the display's actual pixel size."""
import ctypes as c
from functools import lru_cache
import math


def _color(hex_color):
    return c.c_uint32(0xff000000 | int(hex_color[1:], 16))


@lru_cache(maxsize=12)
def raster(size, background, track, gold, bands):
    """Render with GDI+ 8×8 coverage sampling. Tk draws the labels separately."""
    lib = c.WinDLL("gdiplus")
    token, bitmap, graphics = c.c_void_p(), c.c_void_p(), c.c_void_p()
    pixels = (c.c_ubyte * (size*size*4))()
    scale = size/200

    def call(fn, *args):
        status = getattr(lib, fn)(*args)
        if status:
            raise OSError(f"{fn}: GDI+ status {status}")

    def rect(x,y,r):
        return tuple(c.c_float(v*scale) for v in (x-r,y-r,2*r,2*r))

    def pointer(radius, width, fraction):
        angle = fraction * math.tau
        ux, uy = math.sin(angle), -math.cos(angle)
        light = int(background[1:3], 16) > 160
        edge, center = ("#AB691D", "#FFE19B") if light else ("#E7BC78", "#FFF1CF")

        def fill(color, points):
            coords = []
            for z, t in points:
                coords.extend(((100+(radius+z)*ux-t*uy)*scale,
                               (100+(radius+z)*uy+t*ux)*scale))
            vertices = (c.c_float * len(coords))(*coords)
            brush = c.c_void_p()
            call("GdipCreateSolidFill", _color(color), c.byref(brush))
            try:
                call("GdipFillPolygon", graphics, brush, vertices, len(points), 0)
            finally:
                lib.GdipDeleteBrush(brush)

        # Cut a narrow channel through the arc so the hand stays legible on mint.
        half = width/2
        tip = half+5
        fill(background, [(-half-2,-2), (half+3,-2), (half+3,2), (-half-2,2)])
        fill(edge, [(-half-3,0), (-half,-1.05), (tip,-.8), (tip,.8), (-half,1.05)])
        fill(edge, [(tip+4.4,0), (tip+1.1,1.1), (tip,3.8), (tip-1.1,1.1),
                    (tip-4.4,0), (tip-1.1,-1.1), (tip,-3.8), (tip+1.1,-1.1)])
        fill(center, [(tip+2.5,0), (tip,1.25), (tip-2.5,0), (tip,-1.25)])

    call("GdiplusStartup",c.byref(token),(c.c_uint32*8)(1),None)
    try:
        call("GdipCreateBitmapFromScan0",size,size,4*size,0x26200A,pixels,c.byref(bitmap))
        call("GdipGetImageGraphicsContext",bitmap,c.byref(graphics))
        call("GdipGraphicsClear",graphics,_color(background))
        if lib.GdipSetSmoothingMode(graphics,5):  # AntiAlias8x8 on supported versions
            call("GdipSetSmoothingMode",graphics,4)
        call("GdipSetPixelOffsetMode",graphics,4)
        # Minute marks stay outside both tracks and the two gold hands.
        pen = c.c_void_p()
        call("GdipCreatePen1",_color(track),c.c_float(max(1,scale*1.15)),2,c.byref(pen))
        try:
            for tick in range(60):
                angle = math.tau*tick/60
                coords = []
                for r in (90 if tick%5==0 else 94,97):
                    coords += [c.c_float((100+r*math.sin(angle))*scale),
                               c.c_float((100-r*math.cos(angle))*scale)]
                call("GdipDrawLine",graphics,pen,*coords)
        finally:
            lib.GdipDeletePen(pen)
        for radius,width,percent,ink,position in bands:
            pen = c.c_void_p()
            bounds = rect(100,100,radius)
            call("GdipCreatePen1",_color(track),c.c_float(width*scale),2,c.byref(pen))
            try:
                if percent != 100:
                    call("GdipDrawEllipse",graphics,pen,*bounds)
                if percent:
                    call("GdipSetPenColor",pen,_color(ink))
                    if percent == 100:
                        call("GdipDrawEllipse",graphics,pen,*bounds)
                    else:
                        call("GdipSetPenStartCap",pen,2)
                        call("GdipSetPenEndCap",pen,2)
                        call("GdipDrawArc",graphics,pen,*bounds,c.c_float(-90),c.c_float(3.6*percent))
                if position is not None:
                    pointer(radius,width,position)
            finally:
                lib.GdipDeletePen(pen)
        call("GdipFlush",graphics,1)
    finally:
        if graphics:
            lib.GdipDeleteGraphics(graphics)
        if bitmap:
            lib.GdipDisposeImage(bitmap)
        lib.GdiplusShutdown(token)
    raw = bytes(pixels)
    rgb = bytearray(size*size*3)
    rgb[0::3],rgb[1::3],rgb[2::3] = raw[2::4],raw[1::4],raw[0::4]
    return f"P6\n{size} {size}\n255\n".encode()+rgb

