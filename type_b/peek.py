"""Manual screen-edge attachment and the approved A ↔ B timeline."""
from dataclasses import dataclass
from math import sin

STEPS = 24
SNAP = 8
RELEASE = 16
LIFT = 45  # 1.50 seconds, both the reach and the rotation at 30 Hz
FADE = LIFT + 24
SEQUENCE = FADE + 21
ORIGINAL_LIFT = 21
CAST_FPS = 30
HOLD = 200
HOLD_FPS = 25
PAGE = 25


def drop_side(rect, work):
    """Only used on a drag release, before clamping to the work area."""
    if rect.left <= work.left + SNAP:
        return "left"
    if rect.right >= work.right - SNAP:
        return "right"
    return None


@dataclass
class Dock:
    side: str
    position: float = 0.
    previous: float | None = None
    breath_start: float | None = None
    hover_point: tuple | None = None
    lift: float = 0.
    loop_start: float | None = None
    release: float | None = None

    def x(self, work, width):
        return work.left if self.side == "left" else work.right - width

    def playback(self, now, active, working, reduced):
        """Return (peek index, optional cast index, seconds to next sample)."""
        dt = 0 if self.previous is None else min(.05, max(0., now-self.previous))
        step = dt*CAST_FPS
        if reduced:
            self.lift = float(LIFT if working else 0)
            self.loop_start = self.release = None
        elif self.release is not None:
            # A second job can arrive before the fingers reach the edge.
            # Retrace the current arc, without jumping to the start pose.
            self.release = round(self.release + (-step if working else step), 8)
            if self.release <= FADE:
                self.release = None
                self.lift = LIFT
            elif self.release >= SEQUENCE:
                self.release = None
        elif working and self.position == 1.:
            self.lift = min(LIFT, round(self.lift + step, 8))
        elif not working:
            if self.lift == LIFT:
                self.release = float(FADE)
                self.lift = 0.
            else:
                # A cancelled pickup never flashes the fully charged orb.
                self.lift = max(0., round(self.lift - step, 8))
            self.loop_start = None
        extended = active or working or self.lift > 0 or self.release is not None
        frame = self.sample(now, extended, reduced)
        if working or self.lift or self.release is not None:
            self.breath_start = None
            if self.release is not None:
                return STEPS, min(SEQUENCE-1, round(self.release)), 1/CAST_FPS
            if self.lift == LIFT:
                if reduced:
                    return STEPS, LIFT, .05
                if self.loop_start is None:
                    self.loop_start = now
                elapsed = max(0., now-self.loop_start)
                first = (FADE-LIFT)/CAST_FPS
                if elapsed+1e-8 < first:
                    return STEPS, LIFT + min(FADE-LIFT-1, int(elapsed*CAST_FPS+1e-6)), 1/CAST_FPS
                tick = int((elapsed-first)*HOLD_FPS+1e-6) % HOLD
                return STEPS, SEQUENCE+tick, 1/HOLD_FPS
            if self.lift:
                return STEPS, round(self.lift), 1/CAST_FPS
        moving = self.position != float(extended)
        return frame, None, (.600 if extended else .720)/STEPS if moving else .05

    def sample(self, now, active, reduced):
        dt = 0 if self.previous is None else min(.05, max(0., now-self.previous))
        self.previous = now
        if reduced:
            self.position = float(active)
        elif active:
            self.position = min(1., self.position + dt/.600)
        else:
            self.position = max(0., self.position - dt/.720)
        frame = round(STEPS*self.position)
        # Only B breathes. Returning to A always selects the same immutable cel.
        if reduced or frame != STEPS:
            self.breath_start = None
            return frame
        if self.breath_start is None:
            self.breath_start = now
        lift = round(2*sin((now-self.breath_start)/.69))
        return STEPS + {-2:2, -1:1, 0:0, 1:3, 2:4}[lift]
