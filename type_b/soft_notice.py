"""Play the short amber-orb cue once per local budget or 5-hour window."""
from functools import lru_cache
from math import isfinite

from type_b import budget, motion, quota_service, sprites


FILE = "soft-notices.json"
DURATION = 3.
REDUCED_DURATION = 1.5


@lru_cache(maxsize=1)
def _work_frames():
    return sprites._strip_frames("magic-notice.png", 56, 68, motion.ORB_FRAMES * 4, True)


def _work_cue(pose, pixels, t, frames):
    # All four patches follow the LIVE orb tick, independent of the 3 s cue.
    # The two highlights peak at the same times as the original warning.
    def ease(a, b):
        u = min(1., max(0., (t-a)/(b-a)))
        return u*u*(3-2*u)

    rise = ease(0,.23) + ease(.23,.46) + ease(.46,.72)
    fall = ease(2.53,2.69) + ease(2.69,2.85) + ease(2.85,3)
    glint = (ease(.72,1.13)*(1-ease(1.21,1.78))
             + .7*ease(1.85,2.26)*(1-ease(2.29,2.53)))
    level = rise+glint-fall
    if level <= 0:
        return pixels
    first = pose.orb*4
    tiles = frames[first:first+4]
    out = bytearray(pixels)
    stride = sprites.W*4
    row_size = 56*4
    # Only light changes between registered orb variants. Keep the original
    # body and alpha, including the cuff outlines and the live wing motion.
    start = 94
    offset = (start-70)*row_size
    live = b''.join(pixels[y*stride+68*4:y*stride+124*4] for y in range(start,138))
    variants = [live] + [tile[offset:] for tile in tiles]
    lo = min(3, int(level))
    light = sprites.dissolve(variants[lo], variants[lo+1], round(8*(level-lo)), True)
    sprites._stamp(out, light, 68, start, 56)

    # A single gaze per frame. Natural blinks still belong to the caster.
    if level >= .5:
        face = tiles[min(2, int(level-.5))]
        # Carry the reflected light across both cheeks, even during a blink.
        top = 90 if pose.frame else 70
        sprites._stamp(out, face[(top-70)*row_size:offset], 68, top, 56)
    return bytes(out)


class Notices:
    def __init__(self):
        self.seen = {k:v for k,v in quota_service._read(FILE).items()
                     if type(v) in (float,int) and isfinite(v)}
        self.pending = {}
        self.active = {}
        self.started = None
        self.failed = False

    def _mark(self, keys, now):
        self.seen = {k:v for k,v in self.seen.items() if v > now}
        self.seen.update(keys)
        try:
            quota_service._write(FILE, self.seen)
        except OSError:
            pass  # Keep session deduplication if local storage is unavailable.

    def observe(self, status, options, now):
        reasons = budget.due(status, options, now)
        self.pending = {k:v for k,v in reasons.items() if k not in self.seen}
        if not reasons.keys() & self.active.keys():
            self.started = None
            self.active = {}
        if not self.pending:
            return
        # A jump straight to the system threshold must not double-notify.
        if budget.critical(status, now) or self.started is not None:
            self._mark(self.pending, now)
            self.pending = {}

    def begin(self, now, clock):
        self.started = clock
        self.active, self.pending = self.pending, {}
        self._mark(self.active, now)

    def paint(self, pose, pixels, now, clock, reduced, blocked):
        if self.failed or (self.started is None and not self.pending):
            return pixels
        if (blocked or pose.action not in ("idle","magic") or pose.event or
                any(x is not None for x in (pose.source,pose.cast,pose.release,pose.nod,
                    pose.notice,pose.touchdown,pose.drowsy,pose.hover,pose.pet,pose.poke))):
            self.started = None
            return pixels
        working = pose.action == "magic" and not reduced
        try:
            frames = _work_frames() if working else sprites.notice_frames()
        except (OSError, ValueError):
            self.failed = True
            return pixels
        if self.started is None:
            self.begin(now, clock)
        elapsed = clock-self.started
        if elapsed+1e-7 >= (REDUCED_DURATION if reduced else DURATION):
            self.started = None
            return pixels
        if reduced:
            return frames[37]
        if working:
            return _work_cue(pose, pixels, elapsed, frames)
        index = int(elapsed*30)
        mix = min(8,round(72*min(elapsed,3-elapsed)))
        return sprites.dissolve(pixels,frames[index],mix,True)
