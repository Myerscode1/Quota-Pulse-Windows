"""Clock-driven poses shared by the desktop and settings preview."""
from functools import lru_cache
from math import ceil, cos, exp, floor, hypot, pi, sin
import heapq
import random
from typing import NamedTuple
from type_b import art


class Pose(NamedTuple):
    action: str
    frame: int = 0
    lift: float = 0
    compression: int = 0
    lean: float = 0
    orb: int = 0
    source: object = None
    mix: int = 8
    event: str = ""
    step: int = 0
    breath: int | None = None
    gaze: int = 0
    tail: int | None = None
    hair: int | None = None
    wings: int | None = None
    stance: int | None = None
    cast: int | None = None
    release: int | None = None
    notice: int | None = None
    bubble: int = 0
    grip: int | None = None
    nod: int | None = None
    takeoff: int | None = None
    cruise: int | None = None
    airflow: tuple[int, int, int] | None = None
    bank: "Bank | None" = None
    drag: "DragPose | None" = None
    touchdown: int | None = None
    drowsy: "Drowsy | None" = None
    sleep_mark: int | None = None
    tracking: "CursorLook | None" = None
    hover: "HoverPose | None" = None
    pet: "PetPose | None" = None
    poke: "PokePose | None" = None
    held_orb: int | None = None


# The wink holds frame 7 for six ticks, then the eye reopens before the
# blush and sideways glance finish fading. Each cheek has its own strip.
POKE_FRAMES = 21


class PokePose(NamedTuple):
    face: int
    side: int  # direction of the dodge, opposite the touched cheek
    head: float
    recoil: float
    tilt: int = 0

    def settle(self, progress):
        if progress>=1:
            return None
        weight = 1-_ease(progress,0,1)
        # An interrupted release must not run backwards and close the eye again.
        end = 0 if self.face<7 else POKE_FRAMES
        face = round(end+(self.face-end)*weight)
        return PokePose(face,self.side,self.head*weight,self.recoil*weight,round(self.tilt*weight))


class PetPose(NamedTuple):
    lid: int
    blush: int
    lean: float
    dip: float

    def settle(self, progress):
        if progress>=1:
            return None
        weight = 1-_ease(progress,0,1)
        return PetPose(round(self.lid*weight),round(self.blush*weight),
                       self.lean*weight,self.dip*weight)


class HoverPose(NamedTuple):
    tilt: int
    tip: int

    def settle(self, progress):
        weight = 1-_ease(progress,0,1)
        return HoverPose(round(self.tilt*weight),round(self.tip*weight)) if weight else None


class CursorLook(NamedTuple):
    x: int
    y: int
    yaw: int
    pitch: int

    def settle(self, progress):
        if progress>=1:
            return None
        weight = 1-_ease(progress,0,1)
        return CursorLook(*(round(v*weight) for v in self))


class WakeEdge(NamedTuple):
    phase: int
    mark: int | None
    weight: int


class Drowsy(NamedTuple):
    lid: int   # 0 fully open, 7 shut
    dip: float   # chin travel in 24 steps, fractional for slow breathing
    mouth: int = 0
    stretch: int = 0
    tilt: float = 0
    hands: int = 0  # chest clasp to low overlap
    sleeping: bool = False  # use the quiet hair, wing and plume drawings
    wake_edge: WakeEdge | None = None

    def recovering(self, progress):
        if progress >= 1:
            return None
        # If interrupted, fold from the current span.
        # An opening wing must not finish stretching before it can fold.
        fold = max(self.stretch,42-self.stretch)
        wing = round(fold+(42-fold)*progress)
        return Drowsy(round(self.lid*(1-progress)),round(self.dip*(1-progress)),
                      round(self.mouth*(1-progress)**2),
                      self.stretch if not progress else wing%42,
                      round(self.tilt*(1-_ease(progress,0,1))),
                      round(self.hands*(1-_ease(progress,0,1))))


class DragPose(NamedTuple):
    dx: float
    dy: float
    pitch: float
    arms: int
    legs: int


class Bank(NamedTuple):
    step: int       # -6 left profile, 0 facing forward, +6 right profile
    direction: int
    flight: Pose    # live wingbeat and airflow, never an overlaid profile


FLIGHT = ("left", "right")
TURN_EDGE, TURN_FRONT = 6, 2
FLIGHT_FRAMES = 8
CRUISE_FPS = 30
# Closest original cel for each new drawing. The same clock continues
# across a turn. Both strokes start at the bottom of the downstroke.
CRUISE_KEYS = (3,3,4,4,4,5,5,5,6,6,6,6,7,7,7,7,0,0,1,2,
               3,3,4,4,4,5,5,5,6,6,6,6,6,7,7,7,7,7,0,0,1,2)
CRUISE_FRAMES = len(CRUISE_KEYS)
AIR_MIN, AIR_MAX = -6, 26
# Decay and damped frequency (per second) for loose locks, cloth and tail.
AIR_RESPONSE = ((19,16),(11,12),(6.5,8))
LIMB_STEPS = 12
TAKEOFF_FPS, TAKEOFF_FRAMES = 30, 18
TAKEOFF_PUSH, TAKEOFF_PROFILE = 6, 11
LANDING_FRONT, LANDING_REACH, LANDING_FRAMES = 4, 8, 24
# Two frames of reach, first contact, knee flexion, then a small recovery.
# A negative value at the end is a rise at the hips with both soles fixed.
LANDING_DROP = (-4,-2,0,2,4,6,6,5,3,1,0,-1,-1,0,0,0)
LANDING_WINGS = (21,21,21,20,19,17,15,12,9,6,4,2,1,None,None,None)
# The tuft hangs back on the way down, then dips after the knees.
LANDING_TAIL = (20,20,19,16,11,4,152,144,139,143,150,0,5)
BREATH_FRAMES = 48
BREATH_SECONDS = 4.0
DROWSY_SECONDS = 3.8
YAWN_SECONDS = 2.4
SETTLE_SECONDS = 2.0
SLEEP_FPS = 8
SLEEP_MARK_FRAMES = 3*SLEEP_FPS
SLEEP_HAND_STEPS = 40
YAWN_START = YAWN_SECONDS+SETTLE_SECONDS
BEDTIME_SECONDS = DROWSY_SECONDS+YAWN_START
DROWSY_LIDS = 6
DROWSY_DIP = 24
YAWN_TILT = 48
HAIR_FRAMES = 2 * BREATH_FRAMES
STRETCH_FRAMES = 48
STRETCH_STARTS = (12, 114)
SHIFT_STEPS = 21
SHIFT_START, SHIFT_RETURN = 72, 162
STANCE_PERIOD = 384
CAST_FRAMES, CAST_FPS = 24, 30
CAST_DRAW_START = 4
RELEASE_FRAMES, RELEASE_FPS = 30, 30
RELEASE_DRAW_START = 8
NOTICE_FPS, NOTICE_DRAW_START, NOTICE_HOLD = 30, 4, 24
NOD_FRAMES, NOD_DRAW_START = 24, 3
BUBBLE_FRAMES, BUBBLE_FPS = 48, 12
WAIT_GRIP_FRAMES, WAIT_WING_FRAMES, WAIT_TAIL_FRAMES = 42, 60, 96
ORB_FRAMES, ORB_FPS = 128, 16
ORB_CAST_START = 18
MAGIC_BREATH_FRAMES = ORB_FRAMES // 2
TAIL_FRAMES = 156
TAIL_REST = (0,45,78,121,TAIL_FRAMES)
TAIL_SECONDS = 13.0
GAZE_STEPS = (-2, -1, 1, 2)
EYE_CENTER = (96,82)
CURSOR_RADIUS = 244
HOVER_TIPS = (-2,-1,1,2,3,4,5,6,7,8)
TURN_STEPS = 20
CURSOR_EYES = tuple((x,y) for y in range(-2,3) for x in range(-3,4) if x or y)
INTERVAL = 33
EVENT_PRIORITY = {"warn": 0, "recharge": 1, "celebrate": 2}
STATE_PRIORITY = {"pending":0, "magic":1, "left":2, "right":2, "sleep":3, "idle":4}


def bubble_index(elapsed):
    opening = floor(elapsed*NOTICE_FPS+1e-7)
    if opening < NOTICE_HOLD:
        return max(0, opening)
    held = elapsed-NOTICE_HOLD/NOTICE_FPS
    return NOTICE_HOLD+floor(held*BUBBLE_FPS+1e-7)%BUBBLE_FRAMES


def requested_state(*requests):
    """Only live intents compete; clearing an approval cannot replay an old drag."""
    queue = [(STATE_PRIORITY[action],action) for action in requests if action]
    heapq.heapify(queue)
    return heapq.heappop(queue)[1]


def nod_lead(wait):
    # For a quick answer, finish just the undrawn part of the entrance.
    return (NOTICE_HOLD-wait.notice+2)//3


def can_takeoff(pose):
    return (pose is not None and pose.action == "idle" and pose.breath is not None
            and pose.release is None)


@lru_cache(maxsize=8)
def _eye_events(seed, block):
    """Plan the next 30 seconds once. Missed timer ticks never queue up blinks."""
    rng = random.Random((seed << 32) + block)
    blinks, glances = [], []
    double = rng.choice((1, 2, 3, 4, 5, None))
    # Only two or three brief looks per block, between blinks.
    looks = {rng.randrange(2), rng.randrange(2, 4), rng.choice((4, 5, None))}
    direction = rng.choice((-1, 1))
    for i in range(6):
        start = 3 + 5*i + rng.uniform(-.9, .9)
        close = rng.uniform(.035, .048)
        hold = rng.uniform(.052, .105)
        reopen = rng.uniform(.055, .082)
        blinks.append((start, close, hold, reopen))
        if i == double:
            second = start + close + hold + reopen + rng.uniform(.135, .215)
            blinks.append((second, .035, .05, .055))
        if i in looks:
            duration = rng.uniform(.8, 1.4)
            end = start - rng.uniform(.32, .68)
            glances.append((max(1., end-duration), end, direction))
            if rng.random() < .8:
                direction = -direction
    return blinks, glances


def _idle_eyes(t, seed=0):
    block, phase = divmod(t, 30)
    blinks, glances = _eye_events(seed, int(block))
    for start, close, hold, reopen in blinks:
        elapsed = phase - start
        if 0 <= elapsed < close + hold + reopen:
            return (2 if close <= elapsed < close + hold else 1), 0
    for start, end, direction in glances:
        if start <= phase < end:
            # Quick saccade, quiet fixation, slightly slower return.
            step = 1 if phase-start < .05 or end-phase < .085 else 2
            return 0, direction * step
    return 0, 0


@lru_cache(maxsize=8)
def _waiting_eye_events(seed, block):
    # Leave the first look at the user uninterrupted. Pick two long gaps
    # between blinks, skipping the short pause inside a double blink.
    blinks, _ = _eye_events(seed, block)
    gaps = [(a[0], b[0]) for a,b in zip(blinks,blinks[1:]) if b[0]-a[0] > 2]
    rng = random.Random((seed << 32) + block + 0xE1E5)
    looks = []
    for left,right in (gaps[0],gaps[3]):
        start = left + (right-left)*rng.uniform(.36,.54)
        looks.append((start,start+rng.uniform(.66,.94)))
    return blinks, looks


def _waiting_eyes(t, seed):
    block, phase = divmod(t,30)
    blinks, looks = _waiting_eye_events(seed,int(block))
    for start,close,hold,reopen in blinks:
        elapsed = phase-start
        # Two travelling lids each way, then a brief full closure. Opening
        # takes a little longer than closing, even on a second quick blink.
        close += .033
        reopen += .025
        if 0 <= elapsed < close:
            return (1 if elapsed < close/2 else 2), 0
        if close <= elapsed < close+hold:
            return 3, 0
        if close+hold <= elapsed < close+hold+reopen:
            return (2 if elapsed < close+hold+.44*reopen else 1), 0
    for start,end in looks:
        if start <= phase < end:
            # Short upward saccade and a softer return to eye contact.
            step = min(int((phase-start)/.038),int((end-phase)/.056),2)
            return 0, step+1
    return 0, 0


def _idle_wings(tick):
    # Each four-second stretch includes the matching hair behind the wings.
    # Between stretches the ordinary idle pose needs no extra patch.
    phase = tick % (2 * HAIR_FRAMES)
    for i, start in enumerate(STRETCH_STARTS):
        if start <= phase < start + STRETCH_FRAMES:
            return i * STRETCH_FRAMES + phase - start
    return None


def _idle_stance(tick):
    # Shift in the quiet interval after the first stretch. The smaller
    # stretch happens while the weight is already on the supporting foot.
    phase = tick % STANCE_PERIOD
    if SHIFT_START < phase < SHIFT_RETURN + SHIFT_STEPS:
        return min(phase-SHIFT_START, SHIFT_STEPS) + max(0, phase-SHIFT_RETURN)
    return None


def _waiting_body(tick):
    # One shift in 24 seconds. Lead with the hands and let the wings
    # fold a little later. The tail follows its own eight-second cycle.
    phase = tick % 288
    grip = next((phase-s for s in (3,85,201) if s <= phase < s+WAIT_GRIP_FRAMES),None)
    wings = next((phase-s for s in (9,123) if s <= phase < s+WAIT_WING_FRAMES),None)
    tail = (tick-15) % WAIT_TAIL_FRAMES if tick >= 15 else None
    stance = None
    if 74 < phase < 138+SHIFT_STEPS:
        stance = min(phase-74,SHIFT_STEPS)+max(phase-138,0)
    return grip,wings,tail,stance


def cruise_tick(t):
    return floor(t*CRUISE_FPS+1e-7) % CRUISE_FRAMES


def flight_phase(tick):
    return 2*pi*(tick/20 if tick < 20 else (tick-20)/22)


def _spring(state, target, dt, decay, frequency):
    """Exact damped spring step for a held speed, including delayed ticks."""
    position,velocity = state
    delta = position-target
    fade = exp(-decay*dt)
    c = cos(frequency*dt)
    s = sin(frequency*dt)/frequency
    return (target+fade*(delta*c+(velocity+decay*delta)*s),
            fade*(velocity*c-(decay*velocity+(frequency**2+decay**2)*delta)*s))


class CursorMotion:
    """Follow a nearby pointer in eye-relative pixels, without moving the pet."""
    def __init__(self, now, point, gaze):
        self.at = self.entered = self.moved = now
        self.anchor = point
        self.eyes = [(gaze/3,0.),(0.,0.)]
        self.head = [(0.,0.),(0.,0.)]
        self.last = CursorLook(gaze,0,0,0)

    def sample(self, now, point):
        dt = min(.1,max(0.,now-self.at))
        self.at = now
        x,y = point or (0.,0.)
        distance = hypot(x,y)
        if point is not None and hypot(x-self.anchor[0],y-self.anchor[1])>=5:
            self.moved,self.anchor = now,point
        # Ignore fast passes. Ease off at the boundary and when the cursor
        # rests, so a parked pointer never suppresses idle glances forever.
        if now-self.entered < .055:
            return None
        strength = (1-_ease(distance,152,CURSOR_RADIUS))*(1-_ease(now-self.moved,2.2,3.2))
        scale = strength/max(52.,distance)
        for i,target in enumerate((x*scale,y*scale)):
            # The neck trails the gaze, including on quick direction changes.
            self.head[i] = _spring(self.head[i],self.eyes[i][0],dt,10,5)
            self.eyes[i] = _spring(self.eyes[i],target,dt,32,8)
        def step(value,limit,previous):
            scaled = value*limit
            if abs(scaled-previous)<.60:
                return previous
            return min(limit,max(-limit,round(scaled)))
        self.last = CursorLook(*(step(state[0],limit,prev) for state,limit,prev in
                                 zip(self.eyes+self.head,(3,2,TURN_STEPS,TURN_STEPS),self.last)))
        return self.last if any(self.last) else None


class HeadStroke:
    """A short left-right pass through the hair, with no mouse button."""
    def __init__(self):
        self.anchor = None
        self.active = None

    def stroke(self, now, cursor):
        if cursor is None:
            self.anchor = None
            return 0
        x,y = cursor
        # Eye-relative oval, above the lashes and inside the crown.
        if (x/46)**2 + ((y+36)/23)**2 > 1:
            self.anchor = None
            return 0
        if self.anchor is None or now-self.started>1.35 or now-self.last>.18:
            self.started,self.anchor,self.extreme,self.side = now,x,x,0
        self.last = now
        # A pause before the first stroke is not part of the gesture.
        if not self.side and abs(x-self.anchor)<=3:
            self.started = now
        if not self.side and abs(x-self.anchor)>=14:
            self.side = 1 if x>self.anchor else -1
            self.extreme = x
        if self.side:
            if (x-self.extreme)*self.side>0:
                self.extreme = x
            elif (self.extreme-x)*self.side>=12:
                self.anchor = None
                return -self.side if now-self.started>=.12 else 0
        return 0

    def sample(self, pose, now, cursor):
        if self.active is None:
            direction = self.stroke(now,cursor)
            if not direction:
                return pose
            self.active = now,direction,(0,4,7)[pose.frame],pose.hover
        start,side,initial,hover = self.active
        t = now-start
        if t>=1.94:
            self.active = None
            return pose
        # Finish a blink already in progress before the open-eyed reaction.
        lid = round(initial*(1-_ease(t,0,.14)))
        blush = round(8*_ease(t,.14,.66)*(1-_ease(t,1.03,1.76)))
        # Tuck the chin, nuzzle once, then lift slowly as the flush fades.
        lean = side*(_ease(t,.19,.72)-1.13*_ease(t,.76,1.39)+.13*_ease(t,1.39,1.81))
        dip = 1.85*_ease(t,.03,.46)-.62*_ease(t,.46,.82)-1.23*_ease(t,1.08,1.83)
        weight = _ease(t,0,.30)*(1-_ease(t,1.36,1.94))
        return pose._replace(frame=0,gaze=0,
            tracking=pose.tracking.settle(weight) if pose.tracking else None,
            hover=hover.settle(t/.34) if hover else None,
            pet=PetPose(lid,blush,round(lean,3),round(dip,3)))


class QuotaHover:
    """One response to a visible popup. Keep the direction from first contact."""
    def __init__(self, now, cursor, blink):
        self.start = now
        self.side = 1 if cursor and cursor[0]>3 else -1
        self.blink = blink
        self.consumed = False
        self.left = None

    def sample(self, pose, now, visible):
        if not visible and self.left is None:
            self.left = now
        if self.consumed:
            return pose
        t = now-self.start
        # On early departure finish a blink already in progress, but
        # unwind the head and plume directly from their current angles.
        u = t if self.left is None else self.left-self.start
        release = 1-_ease(t-u,0,.34)
        lean = _ease(u,.025,.53)-.18*_ease(u,.54,.84)-.82*_ease(u,1.05,2.08)
        tip = 8*_ease(u,.18,.67)-10*_ease(u,.67,1.21)+2*_ease(u,1.21,1.72)
        angle = self.side*round(36*lean*release)
        bend = round(tip*release)
        frame = pose.frame
        if self.blink and t<.55:
            if u<.05 or t>=.30:
                frame = 0
            else:
                frame = 2 if .115<=t<.21 else 1
        return pose._replace(frame=frame,hover=HoverPose(angle,bend) if angle or bend else None)


class DragMotion:
    """Sample pointer travel once per drawing, independent of mouse report rate."""
    def __init__(self, pointer, now):
        self.pointer,self.at = pointer,now
        self.x = self.y = self.arms = self.legs = (0.,0.)

    def sample(self, pointer, now, pose):
        dt = now-self.at
        if dt > 0:
            vx,vy = ((end-start)/dt for start,end in zip(self.pointer,pointer))
            self.pointer,self.at = pointer,now
            scale = hypot(vx,vy,330)
            vx,vy = vx/scale,vy/scale
            # The derivative of a spring following velocity peaks on a pull
            # and reverses on a stop. A steady pull has no permanent offset.
            self.x = _spring(self.x,vx,dt,12,17)
            self.y = _spring(self.y,vy,dt,13,17)
            facing = 1 if pose.action=="right" else -1
            self.arms = _spring(self.arms,facing*vx+.66*vy,dt,10,16)
            self.legs = _spring(self.legs,facing*vx+.55*vy,dt,7,12)
        def limit(x,bound):
            return max(-bound,min(bound,x))
        phase = flight_phase(pose.cruise or 0)
        # A small pendulum motion continues between pulls. The boots follow
        # the cuffs later in the beat and settle more slowly after a stop.
        arms = -self.arms[1]+2.4*sin(phase-1.1)
        legs = -1.45*self.legs[1]+3.8*sin(phase-2.1)
        return DragPose(round(limit(-.44*self.x[1],4.2),2),
                        round(limit(-.30*self.y[1],2.6),2),
                        round(limit(-.0035*self.x[1],.035),4),
                        round(limit(arms,LIMB_STEPS)),round(limit(legs,LIMB_STEPS)))


def frame_index(action, t, reduced=False):
    if reduced:
        return 0
    if action == "idle":
        return _idle_eyes(t)[0]
    if action in FLIGHT:
        return CRUISE_KEYS[cruise_tick(t)]
    if action == "sleep":
        return (0, 1, 2, 3, 2, 1)[int(t * 1.35) % 6]
    return 0


def _ease(t,a,b):
    u = min(1.,max(0.,(t-a)/(b-a)))
    return u*u*(3-2*u)


def _yawn_pose(idle,t):
    # Keep the clasped hands on the original breathing drawing throughout.
    # The lips part first, then the wings stretch and settle.
    # Keep the chin where the sleepy blink left it. Let the head drift
    # to one side and come to rest just before the wings finish folding.
    tilt = round(YAWN_TILT*_ease(t,.18,2.05))
    mouth = _ease(t,.09,.83)*(1-_ease(t,1.32,1.94))
    stretch = round(42*(t-.42)/1.9)
    look = Drowsy(7,13,round(12*mouth),
                  stretch if 0<stretch<42 else 0,tilt)
    return idle._replace(frame=0,gaze=0,drowsy=look)


def _settle_standing(start, elapsed):
    """Ease the existing yawn into a quiet stance without swapping drawings."""
    u = elapsed / SETTLE_SECONDS
    if u <= 0:
        return start
    if u >= .98:
        return standing_sleep(0)._replace(action="idle")

    def rest(value, period, end):
        if value is None:
            return None
        distance = (value+period//2)%period-period//2
        return (value-round(distance*_ease(u,0,end)))%period

    # Settle the feet first, then let the wing and plume catch up.
    stance = rest(start.stance,2*SHIFT_STEPS,.69) or None
    wings = rest(start.wings,STRETCH_FRAMES,.79) or None
    if wings and start.wings >= STRETCH_FRAMES:
        wings += STRETCH_FRAMES
    neutral = min(TAIL_REST,key=lambda i:abs(i-start.tail))
    tail = round(start.tail+(neutral-start.tail)*_ease(u,.04,.93))%TAIL_FRAMES
    beat = rest(start.breath,BREATH_FRAMES,.96)
    hair = (start.hair-start.breath+beat)%HAIR_FRAMES
    dip = 13+round(9*_ease(u,.12,.89))
    tilt = YAWN_TILT+round(7*_ease(u,.04,.54)-4*_ease(u,.54,.94))
    return start._replace(breath=beat,hair=hair,tail=tail,wings=wings,stance=stance,
                          drowsy=Drowsy(7,dip,tilt=tilt,
                                        hands=round(SLEEP_HAND_STEPS*_ease(u,.09,.86))))


def sleep_plume(tick):
    # Fractional idle-tail position for the artist's rig. The nearest
    # ordinary drawing also gives interruptions a matching starting pose.
    angle = 2*pi*(tick%HAIR_FRAMES)/HAIR_FRAMES
    return 3.6*sin(angle)*(1-.28*cos(angle)) - .8*sin(2*angle)


def standing_sleep(t):
    tick = floor(t*SLEEP_FPS+1e-7)
    cycle = tick%HAIR_FRAMES
    # Follow the ribs by a quarter second. Let the chin rest at the end
    # of each longer exhale, then take a slightly shallower second breath.
    u = (cycle%BREATH_FRAMES-2)/BREATH_FRAMES
    rise = _ease(u,0,.40)*(1-_ease(u,.40,.94))
    dip = 22-(4.2 if cycle<BREATH_FRAMES else 2.5)*rise
    tilt = YAWN_TILT+3+1.6*(1-cos(2*pi*cycle/HAIR_FRAMES))-.9*rise
    tail = round(sleep_plume(cycle))
    # Build up three letters once, then replace the fading one every second.
    mark = tick if tick<SLEEP_MARK_FRAMES else SLEEP_MARK_FRAMES-SLEEP_FPS+tick%SLEEP_FPS
    return Pose("sleep",breath=tick%BREATH_FRAMES,hair=tick%HAIR_FRAMES,
                tail=tail%TAIL_FRAMES,
                drowsy=Drowsy(7,dip,tilt=tilt,hands=SLEEP_HAND_STEPS,sleeping=True),
                sleep_mark=mark or None)


def _wake(old, idle, t):
    if old.breath is None:
        old = standing_sleep(0)
    if t >= .97:
        return idle
    # Let the last letters and sleepy edge motions settle while the two
    # sets of hair roots still coincide. Never sweep back through a whole
    # breath just because we woke on the second half of the hair loop.
    weight = round(8*(1-_ease(t,0,.17)))
    edge = WakeEdge(old.hair,old.sleep_mark,weight) if weight else None
    # Crack the lids, pause at half mast, then focus as the chin comes up.
    lid = 7-round(3*_ease(t,.055,.285)+4*_ease(t,.335,.675))
    dip = old.drowsy.dip*(1-_ease(t,.105,.565))
    tilt = old.drowsy.tilt*(1-_ease(t,.14,.705))
    hands = round(old.drowsy.hands*(1-_ease(t,.245,.84)))
    look = Drowsy(lid,dip,tilt=tilt,hands=hands,wake_edge=edge)
    # Inhale into the stretch. The wing rig already delays the outer
    # fingers, so play its forward arc once, with a short hold at the top.
    beat = old.breath+(19-old.breath)*_ease(t,.17,.54)
    beat = round(beat+(idle.breath-beat)*_ease(t,.565,.935))
    spread = round(20*_ease(t,.205,.56)+27*_ease(t,.585,.965))
    wings = spread if 0<spread<STRETCH_FRAMES-1 else idle.wings
    tail = (old.tail+TAIL_FRAMES//2)%TAIL_FRAMES-TAIL_FRAMES//2
    tail = round(tail+(idle.tail-tail)*_ease(t,.23,.955)+3.5*_ease(t,.28,.61)*(1-_ease(t,.61,.94)))
    return idle._replace(frame=0,gaze=0,breath=beat,hair=beat,tail=tail%TAIL_FRAMES,
                         wings=wings,drowsy=look if t<.94 else None)


def _drowsy_pose(idle, elapsed, initial):
    # Finish a blink or glance that was in progress at the boundary.
    # Don't let a scheduled idle glance interrupt the slow blink.
    if elapsed < .22:
        frame,gaze = initial
        amount = 1-elapsed/.22
        return idle._replace(frame=round(frame*amount),gaze=round(gaze*amount))

    def ease(a,b):
        return _ease(elapsed,a,b)

    # Look down, blink slowly and open a little less each time.
    lid = (2*ease(.22,.83)+5*ease(.90,1.23)-5*ease(1.37,1.86)
           +5*ease(2.19,2.64)-3*ease(2.99,3.26)+3*ease(3.38,3.74))
    # Only the second closure carries the chin down. Catch the head
    # partway up, then let it settle before the sleep drawing takes over.
    dip = (.12*ease(.58,1.48)+.88*ease(2.49,2.94)
           -.65*ease(2.98,3.28)+.18*ease(3.38,3.78))
    return idle._replace(frame=0,gaze=0,drowsy=Drowsy(round(lid),round(DROWSY_DIP*dip)))


def magic_pose(t, eye_seed=0):
    # Each pair of breaths spans one orb cycle. Use the same tick for the
    # head, wrists and light, but never quantize a blink to the orb cadence.
    elapsed = t-CAST_FRAMES/CAST_FPS
    tick = floor(elapsed*ORB_FPS+1e-7)
    lid, _ = _idle_eyes(max(0.,elapsed),eye_seed)
    return Pose("magic", frame=lid, breath=tick % MAGIC_BREATH_FRAMES,
                orb=tick % ORB_FRAMES)


class Motion:
    def __init__(self, config=None, *, eye_seed=None):
        self.config = config or art.read()
        self.eye_seed = random.getrandbits(32) if eye_seed is None else eye_seed
        self.wait_seed = self.eye_seed
        self.early_bubble = None
        self.wait_orb = None
        self.action = None
        self.start = self.previous = 0
        self.lean = self.lift = 0.
        self.air = [(0.,0.)]*3
        self.turn_from = None
        self.drag_motion = self.cursor_motion = None
        self.quota_hover = None
        self.poke_start = None
        self.last_blink = float("-inf")
        self.head_stroke = HeadStroke()
        self.landing = None
        self.just_stretched = False
        self.refocus = self.settling = None
        self.last_pose = self.source = None
        self.changed = float("-inf")
        self.duration = 0.
        self.cast_from = None
        self.release_from = None
        self.cast_idle_time = 0.
        self.events = []
        self.playing = None

    def poke(self, now, dx, held=0.):
        """A short click on an idle sprite. Never queue a delayed reaction."""
        old = self.last_pose
        if (held>.32 or self.poke_start is not None or not can_takeoff(old) or old.pet or old.drowsy
                or old.touchdown is not None or old.source is not None):
            return
        # A dead-centre tap uses the same screen-left wink as the B study.
        self.poke_start = now,1 if dx<=0 else -1,old.hover
        self.head_stroke = HeadStroke()

    def _poked(self, pose, now):
        start,side,hover = self.poke_start
        t = now-start
        if t>=1.02:
            self.poke_start = None
            return pose
        tick = round(t*30)
        face = min(tick,7)+max(0,tick-12) if tick<27 else 0
        def arc(a,b,c,d):
            return _ease(t,a,b)*(1-_ease(t,c,d))
        chin = arc(0,.16,.255,.63)
        tilt = round(45*arc(0,.186,.28,.751)-4*arc(.62,.806,.81,1.02))
        weight = _ease(t,0,.09)*(1-_ease(t,.87,1.02))
        return pose._replace(frame=0,gaze=0,
            tracking=pose.tracking.settle(weight) if pose.tracking else None,
            hover=hover.settle(t/.18) if hover else None,
            poke=PokePose(face,side,round(chin,3),round(.14*chin,3),tilt))

    def trigger(self, name):
        """Queue a single fallback overlay. Attention always takes precedence."""
        if name not in EVENT_PRIORITY:
            raise ValueError(name)
        if name not in self.events and name != self.playing:
            self.events.append(name)
            self.events.sort(key=EVENT_PRIORITY.get)

    def next_delay(self, pose, now, reduced=False):
        """Account for painting time during the hand-drawn transitions."""
        if reduced:
            return 200
        if pose.action == "sleep":
            tick = floor((self.previous-self.start)*SLEEP_FPS+1e-7)
            return max(5,ceil((self.start+(tick+1)/SLEEP_FPS-now)*1000))
        if pose.pet or pose.poke or (self.source and self.source.action=="sleep" and pose.action=="idle") or (
                pose.drowsy and (pose.drowsy.mouth or pose.drowsy.stretch or pose.drowsy.tilt)):
            # Count the time spent compositing the mouth and wings within
            # this frame, so the preview can follow the same 30 Hz arc.
            return max(5,ceil((self.previous+1/30-now)*1000))
        if pose.touchdown is not None:
            deadline = self.start + (pose.touchdown+1)*self.landing_interval
            return max(5,ceil((deadline-now)*1000))
        if pose.bank is not None:
            interval = self.duration/(2*TURN_EDGE)
            n = floor((self.previous-self.changed)/interval+1e-7)
            return max(5,ceil((self.changed+(n+1)*interval-now)*1000))
        if pose.takeoff is not None:
            deadline = self.changed + (pose.takeoff+1)/TAKEOFF_FPS
            return max(5, ceil((deadline-now)*1000))
        if pose.cruise is not None:
            tick = floor((self.previous-self.start)*CRUISE_FPS+1e-7)
            return max(5,ceil((self.start+(tick+1)/CRUISE_FPS-now)*1000))
        if pose.nod is not None:
            deadline = self.start + (pose.nod+1)/NOTICE_FPS
            return max(5, ceil((deadline-now)*1000))
        if pose.notice is not None and pose.notice < NOTICE_HOLD:
            deadline = self.start + (pose.notice+1)/NOTICE_FPS
            return max(5, ceil((deadline-now)*1000))
        if pose.cast is not None and pose.action == "magic":
            deadline = self.start + (pose.cast+1)/CAST_FPS
            return max(5, ceil((deadline-now)*1000))
        if pose.release is not None and pose.action == "idle":
            deadline = self.start + (pose.release+1)/RELEASE_FPS
            return max(5, ceil((deadline-now)*1000))
        return INTERVAL

    def _heading(self, now):
        side = 1 if self.action == "right" else -1
        if self.turn_from is None:
            return side*TURN_EDGE
        distance = max(0.,now-self.changed)*2*TURN_EDGE/self.duration
        return side*min(TURN_EDGE,side*self.turn_from+distance)

    def _transition(self, action, now):
        if action != "pending":
            self.early_bubble = None
        cfg, old = self.config, self.last_pose
        if action in FLIGHT and self.action in FLIGHT:
            # Reverse along the same arc. A short change of mind only needs
            # the part of the arc already flown, not another complete turn.
            self.turn_from = self._heading(now)
            self.source = None
            self.changed, self.duration = now,cfg.turn_ms/1000
            return
        self.turn_from = None
        if (old and (old.cast is not None or old.release is not None)
                and now+1e-9 >= self.changed+self.duration):
            # A late tick must not bring back an expired transition.
            old = self._pose(self.action,now,False,0.)
        self.cast_from = self.release_from = None
        self.source, self.changed = old, now
        # A transient sleep request during a job must not restart pickup.
        waking_cast = action=="magic" and now-self.start>=cfg.cooldown_ms/1000
        if old and old.action=="sleep" and old.breath is not None and (action in FLIGHT or waking_cast):
            old = self.source = old._replace(action="idle",sleep_mark=None)
        if action in FLIGHT and can_takeoff(old):
            self.before_takeoff = self.start
            self.duration = TAKEOFF_FRAMES/TAKEOFF_FPS
            return
        if action == "pending":
            # Keep only a drawable front view. Approval input is live on
            # frame zero, even when the spell hasn't finished forming.
            if not old or (old.breath is None and old.cast is None):
                self.source = None
            self.duration = 0.
            return
        if old and old.release is not None and action in ("idle", "magic"):
            # A new job gathers the remaining light from the visible drawing.
            self.release_from, self.source = old.release, old.source
        elif old and old.cast is not None and action in ("idle", "magic"):
            # A short job can stop or resume on any displayed drawing. Keep
            # the original idle sample, never nest a transition in another.
            self.cast_from, self.source = old.cast, old.source
        elif action == "magic" and old and old.action == "idle" and old.breath is not None:
            self.cast_from = 0
            self.cast_idle_time = max(0.,self.previous-self.start)
        elif action == "idle" and old and old.action == "magic" and old.breath is not None:
            self.release_from = 0
        if self.release_from is not None:
            if action == "idle":
                self.duration = (RELEASE_FRAMES-self.release_from)/RELEASE_FPS
            else:
                self.duration = (self.release_from+1)/42
            return
        if self.cast_from is not None:
            if action == "magic":
                self.duration = (CAST_FRAMES-self.cast_from)/CAST_FPS
            else:
                self.duration = min(.30, (self.cast_from+1)/60)
            return
        duration = (cfg.wake_ms if (self.action, action) == ("sleep", "idle") else
                    cfg.work_ms if old and {old.action, action} == {"idle", "magic"} else 0)
        self.duration = duration/1000

    def _acknowledge(self, action, now):
        old = self.last_pose
        if old.nod is None:
            self.start = now
            self.source = old
            self.cast_from = self.release_from = None
            self.duration = 0.
        # A job may start or finish while the head is down. Keep the same
        # drawing and choose the destination only when the nod is complete.
        index = floor((now-self.start)*NOTICE_FPS+1e-7)
        count = NOD_FRAMES+nod_lead(self.source)
        if index < count:
            self.action, self.previous = action, now
            self.last_pose = Pose(action,source=self.source,nod=index)
            return self.last_pose
        end = self.start+count/NOTICE_FPS
        orb = self.source.held_orb
        self.source = self.action = None
        self.changed = float("-inf")
        self.eye_seed += 1
        if orb is not None:
            # Stay on the same live orb clock. If the task ended while
            # waiting, let the usual release start only after the nod.
            self.action = "magic"
            self.start = end-CAST_FRAMES/CAST_FPS-orb/ORB_FPS-count/NOTICE_FPS
            self.last_pose = magic_pose(end-self.start,self.eye_seed)
            return None
        self.last_pose = self._pose("idle",end,False,0.)
        if action == "magic":
            self._transition(action,end)
            self._pose(action,end,False,0.)
        return None

    def sample(self, action, now, reduced=False, velocity=0., *, vertical=0., pointer=None,
               sleep_in=None, cursor=None, quota_visible=False):
        cfg = self.config
        previous = self.last_pose
        if not reduced and action in ("magic", "pending"):
            # Only gate the visual pose. The request remains clickable, and
            # the newest destination wins if work changes during the stretch.
            asleep = self.action == "sleep" and now-self.start >= cfg.cooldown_ms/1000
            waking = (self.action == "idle" and self.source and self.source.action == "sleep"
                      and now < self.changed+self.duration-1e-9)
            if asleep or waking:
                action, cursor, sleep_in, quota_visible = "idle", None, None, False
        if reduced or action!="idle" or (sleep_in is not None and sleep_in<=BEDTIME_SECONDS):
            self.cursor_motion = self.quota_hover = self.poke_start = None
            if self.head_stroke.anchor is not None or self.head_stroke.active is not None:
                self.head_stroke = HeadStroke()
        if reduced or action != "idle":
            self.refocus = None
        if reduced or action != "idle" or sleep_in is None or sleep_in > SETTLE_SECONDS+1e-9:
            self.settling = None
        if pointer is None or reduced or action not in FLIGHT or action != self.action:
            self.drag_motion = None
        if previous and previous.takeoff is not None:
            tick = floor((now-self.changed)*TAKEOFF_FPS+1e-7)
            # The feet are still planted. Let go without a spurious airborne
            # landing, or change heading without replaying the crouch.
            if action == "idle" and tick < TAKEOFF_PUSH:
                self.action, self.last_pose = "idle", self.source
                self.start = self.before_takeoff
                self.source = None
                self.lean = self.lift = 0.
            elif action in FLIGHT and tick < TAKEOFF_PROFILE:
                self.action = action
        if previous and (previous.notice is not None or previous.nod is not None):
            if not reduced and action in ("idle","magic"):
                result = self._acknowledge(action,now)
                if result is not None:
                    return result
            elif previous.nod is not None:
                # A fresh question, drag or reduced motion cancels the exit.
                self.action = self.source = self.last_pose = None
                self.changed = float("-inf")
        if (action != self.action and action not in ("pending","magic") and
                not (self.action in FLIGHT and action=="idle") and
                self.landing is None and
                self.turn_from is None and not (action in FLIGHT and self.action in FLIGHT) and
                not (previous and previous.takeoff is not None) and
                not (action in FLIGHT and self.action == "idle") and
                self.action not in (None,"pending","sleep") and self.cast_from is None and self.release_from is None and
                now-self.changed < cfg.cooldown_ms/1000):
            action = self.action
        if action == "pending" and self.action != "pending":
            prior = previous.source if previous and previous.nod is not None else previous
            self.wait_orb = prior.held_orb if prior else None
            if prior and prior.action == "magic" and prior.release is None:
                if prior.cast is None or prior.cast >= ORB_CAST_START:
                    self.wait_orb = prior.orb
        if action != self.action:
            self._transition(action, now)
        if reduced:
            self.turn_from = None
        if self.turn_from is not None:
            self.action = action
            heading = self._heading(now)
            direction = 1 if action=="right" else -1
            if direction*heading < TURN_EDGE-1e-7:
                # Brake before crossing the front, then regain airspeed.
                # The pointer and the 42-tick wing clock never slow down.
                u = max(0.,(direction*heading+1)/(TURN_EDGE-1))
                u = min(1.,u)
                speed = velocity*u*u*(3-2*u)
                flight = self._pose(action,now,False,speed,vertical)
                if now+1e-9 < self.start:
                    # Reversing during the first downstroke should not snap
                    # back to a static side view.
                    index = TAKEOFF_FRAMES+floor((now-self.start)*TAKEOFF_FPS+1e-7)
                    flight = flight._replace(takeoff=max(TAKEOFF_PROFILE,index))
                step = direction*floor(direction*heading+1e-7)
                self.last_pose = Pose("turn",bank=Bank(step,direction,flight))
                return self.last_pose
            self.turn_from = None
        pose = self._pose(action,now,reduced,velocity,vertical)
        if pointer is not None and action in FLIGHT and not reduced:
            if self.drag_motion is None:
                self.drag_motion = DragMotion(pointer,now)
            # Track motion through the launch so steady speed at handoff
            # cannot be mistaken for a second pull.
            drag = self.drag_motion.sample(pointer,now,pose)
            if pose.cruise is not None:
                pose = pose._replace(drag=drag)
        self.last_pose = pose
        if reduced or action == "pending":
            self.playing = None
            self.cast_from = self.release_from = None
            self.events.clear()
            if reduced or pose.notice >= NOTICE_HOLD:
                self.source = None
            if reduced and action == "pending":
                # Re-enabling animation during the same wait must not
                # replay the alert.
                self.start = min(self.start, now-NOTICE_HOLD/NOTICE_FPS)
            if action == "pending" and self.wait_orb is not None:
                step = 0 if reduced else floor(max(0.,now-self.start)*ORB_FPS+1e-7)
                pose = pose._replace(held_orb=(self.wait_orb+step)%ORB_FRAMES,
                                     notice=NOTICE_HOLD if reduced else pose.notice,
                                     grip=None,wings=None,tail=None,stance=None,compression=0)
            self.last_pose = pose._replace(source=self.source)
            return self.last_pose
        if self.source and self.duration and now+1e-9 < self.changed+self.duration:
            t = (now-self.changed)/self.duration
            if self.release_from is not None:
                if action == "idle":
                    index = min(RELEASE_FRAMES-1, floor((now-self.start)*RELEASE_FPS+1e-7))
                else:
                    index = round(self.release_from*(1-t))
                self.last_pose = pose._replace(source=self.source, release=index)
                return self.last_pose
            if self.cast_from is not None:
                if action == "magic":
                    index = min(CAST_FRAMES-1, self.cast_from + int((now-self.changed)*CAST_FPS+1e-8))
                else:
                    index = round(self.cast_from*(1-t))
                self.last_pose = Pose(action, source=self.source, cast=index)
                return self.last_pose
            if action in FLIGHT:
                if can_takeoff(self.source):
                    index = min(TAKEOFF_FRAMES-1,floor((now-self.changed)*TAKEOFF_FPS+1e-7))
                    follow = max(0,index-TAKEOFF_PROFILE)/(TAKEOFF_FRAMES-TAKEOFF_PROFILE-1)
                    self.last_pose = Pose(action, takeoff=index, lean=round(self.lean*follow),
                                          lift=round(self.lift*follow),
                                          source=self.source if index < TAKEOFF_PUSH else None)
                    return self.last_pose
            if self.source.action == "sleep":
                self.last_pose = _wake(self.source,pose,t)
                return self.last_pose
            return pose._replace(source=self.source, mix=round(8*t*t*(3-2*t)))
        self.source = self.cast_from = self.release_from = None
        if action=="idle" and pose.breath is not None and pose.touchdown is None:
            if sleep_in is not None and 0 < sleep_in <= BEDTIME_SECONDS:
                self.refocus = None
                if sleep_in <= SETTLE_SECONDS+1e-9:
                    if self.settling is None:
                        start = _yawn_pose(pose,YAWN_SECONDS)
                        if previous and previous.action=="idle" and previous.drowsy==start.drowsy:
                            start = previous
                        self.settling = start
                    pose = _settle_standing(self.settling,max(0.,SETTLE_SECONDS-sleep_in))
                elif sleep_in <= YAWN_START:
                    pose = _yawn_pose(pose,YAWN_START-sleep_in)
                else:
                    elapsed = BEDTIME_SECONDS-sleep_in
                    initial = _idle_eyes(max(0.,now-self.start-elapsed),self.eye_seed)
                    pose = _drowsy_pose(pose,elapsed,initial)
            elif previous and previous.drowsy:
                # Hovering or disabling idle sleep brings her attention back.
                if self.refocus is None:
                    self.refocus = now,previous.drowsy
                start,old = self.refocus
                look = old.recovering((now-start)/(.28 if old.stretch or old.tilt else .17))
                if look is None:
                    self.refocus = None
                else:
                    pose = pose._replace(frame=0,gaze=0,drowsy=look)
            elif cursor is not None or self.cursor_motion is not None:
                if cursor is not None and hypot(*cursor)>=CURSOR_RADIUS:
                    cursor = None
                if self.cursor_motion is None and cursor is not None:
                    self.cursor_motion = CursorMotion(now,cursor,pose.gaze)
                if self.cursor_motion is not None:
                    look = self.cursor_motion.sample(now,cursor)
                    if look is not None:
                        pose = pose._replace(gaze=0,tracking=look)
                    elif cursor is None:
                        self.cursor_motion = None
            if not pose.drowsy and (sleep_in is None or sleep_in>BEDTIME_SECONDS):
                hover = self.quota_hover
                if quota_visible and (hover is None or hover.left is not None):
                    blink = not pose.frame and now-self.last_blink>.6
                    hover = self.quota_hover = QuotaHover(now,cursor,blink)
                if hover is not None:
                    pose = hover.sample(pose,now,quota_visible)
                    if hover.left is not None and now-hover.left>=.36:
                        self.quota_hover = None
                if self.poke_start is not None:
                    pose = self._poked(pose,now)
                else:
                    pose = self.head_stroke.sample(pose,now,cursor)
                if (pose.pet or pose.poke) and hover:
                    # Keep the popup visible, without a second tilt on release.
                    hover.consumed = True
                if pose.frame or (pose.pet and pose.pet.lid):
                    self.last_blink = now
            self.last_pose = pose
        if self.playing and now-self.event_start >= .6:
            self.playing = None
        if self.events and (not self.playing or EVENT_PRIORITY[self.events[0]] < EVENT_PRIORITY[self.playing]):
            self.playing = self.events.pop(0)
            self.event_start = now
        if self.playing:
            return pose._replace(event=self.playing,step=int(12*(now-self.event_start)/.6))
        return pose

    def _airflow(self, speed, vertical, dt, phase, elapsed):
        target = 1-exp(-abs(speed)/235)
        # Screen Y increases downward. Climbing lets the tips hang back;
        # descending lifts them without changing direction or body pitch.
        gust = 1-exp(-abs(vertical)/310)
        target += (.7*(1-target) if vertical>0 else -(.19+.48*target))*gust
        # Induced air follows the wing beat even while hovering. Fade the
        # first pulse in after the approved takeoff, never restart on a turn.
        onset = min(1.,elapsed/.2) if self.from_takeoff else 1.
        frames = []
        for i,(decay,frequency) in enumerate(AIR_RESPONSE):
            self.air[i] = _spring(self.air[i],target,dt,decay,frequency)
            amount = self.air[i][0]
            flutter = sin(phase-1.35-i*.65)*(.09+.068*amount)*onset
            frames.append(max(AIR_MIN,min(AIR_MAX,round(20*(amount+flutter)))))
        return tuple(frames)

    def _pose(self, action, now, reduced, velocity, vertical=0.):
        elapsed = max(0, now - self.previous)
        dt = min(.1, elapsed)
        self.previous = now
        if action != self.action:
            if action not in FLIGHT:
                self.air = [(0.,0.)]*3
            self.landing = None
            if self.action in FLIGHT and action == "idle" and not reduced:
                # Use the last drawing actually seen, even on a late mouse-up
                # or halfway through a reversal. Freeze the interval for this run.
                self.landing = self.last_pose
                self.landing_interval = self.config.landing_ms/(1000*LANDING_FRAMES)
            if action == "idle" and self.action is not None and self.cast_from is None:
                self.eye_seed += 1
            if action == "pending":
                self.wait_seed += 1
            if not (action in FLIGHT and self.action in FLIGHT):
                self.start = now
                self.just_stretched = self.action=="sleep" and action=="idle" and not reduced
                if self.just_stretched:
                    # Start the idle clocks under the closing wings. The next
                    # spontaneous stretch and glance must wait for recovery.
                    self.start += max(0.,self.duration-.5)
                if action in FLIGHT:
                    self.from_takeoff = can_takeoff(self.source) and not reduced
                    if self.from_takeoff:
                        self.start += self.duration
                elif self.release_from is not None:
                    if action == "idle":
                        self.start -= self.release_from/RELEASE_FPS
                    else:
                        self.start += self.duration-CAST_FRAMES/CAST_FPS-self.source.orb/ORB_FPS
                elif self.cast_from is not None:
                    if action == "idle":
                        self.start += self.duration-self.cast_idle_time
                    else:
                        self.start -= self.cast_from/CAST_FPS
            self.action = action
        t = max(0., now - self.start)
        if reduced:
            self.lean = self.lift = 0.
            self.landing = None
            if action in FLIGHT:
                self.air = [(0.,0.)]*3
                self.start = min(self.start,now)
                self.from_takeoff = False
            return Pose(action)
        if action in FLIGHT:
            target = max(-12, min(12, velocity * .027))
            self.lean += (target - self.lean) * (1 - exp(-12 * dt))
            cfg = self.config
            if now+1e-9 < self.start:
                # Preserve the approved launch arc up to the first power stroke.
                phase = (now-self.start+11/13)*7
                self.lift += (-cfg.flight_offset+cfg.flight_amplitude*sin(phase)-self.lift)*(1-exp(-10*dt))
                return Pose(action,lift=round(self.lift),lean=round(self.lean))
            tick = cruise_tick(t)
            # Positive lift moves the drawing up. Momentum carries the chest
            # upward for four or five ticks after the wing reaches its low point.
            phase = flight_phase(tick)
            amplitude = cfg.flight_amplitude*(2.2 if tick < 20 else 1.85)
            self.lift = cfg.flight_offset + amplitude*sin(phase+.28)
            if self.from_takeoff and t < .2:
                u = t/.2
                self.lift = -cfg.flight_offset + (self.lift+cfg.flight_offset)*u*u*(3-2*u)
            return Pose(action, CRUISE_KEYS[tick], round(self.lift,2),
                        lean=round(self.lean,1), cruise=tick,
                        airflow=self._airflow(velocity,vertical,min(t,elapsed),phase,t))
        self.lean = self.lift = 0.
        if action == "idle":
            if self.landing is not None:
                i = floor(t/self.landing_interval+1e-7)
                if i < LANDING_REACH:
                    return Pose("turn",touchdown=i,source=self.landing)
                if i >= LANDING_FRAMES:
                    self.landing = None
            frame, gaze = _idle_eyes(t, self.eye_seed)
            # The hair roots share the skull's exact sample, even after a late tick.
            tick = int(t * BREATH_FRAMES / BREATH_SECONDS)
            # Same sampling rate as the chest, different period for the two sweeps.
            tail = int(t * TAIL_FRAMES / TAIL_SECONDS) % TAIL_FRAMES
            # The wake stretch replaces the first scheduled idle stretch.
            wings = None if self.just_stretched and tick<STRETCH_STARTS[0]+STRETCH_FRAMES else _idle_wings(tick)
            idle = Pose(action, frame, breath=tick % BREATH_FRAMES, gaze=gaze,
                        tail=tail, hair=tick % HAIR_FRAMES, wings=wings,
                        stance=_idle_stance(tick))
            if self.landing is None:
                return idle
            # Keep breathing and secondary motion on the live idle clock.
            # The lid softens at contact and reopens before the wings fold.
            j = i-LANDING_REACH
            if i < 17:
                idle = idle._replace(frame=(0,0,0,1,2,2,1,1,0)[j],gaze=0)
            return idle._replace(touchdown=i,compression=LANDING_DROP[j],
                                 tail=LANDING_TAIL[j] if j < len(LANDING_TAIL) else tail,
                                 wings=LANDING_WINGS[j] if i < 21 else idle.wings)
        if action == "sleep":
            return standing_sleep(t)
        if action == "magic":
            return magic_pose(t,self.eye_seed)
        notice = min(NOTICE_HOLD, floor(t*NOTICE_FPS+1e-7))
        held = max(0., t-NOTICE_HOLD/NOTICE_FPS)
        tick = floor(held*BUBBLE_FPS+1e-7)
        grip,wings,tail,stance = _waiting_body(tick)
        lid, gaze = _waiting_eyes(held,self.wait_seed)
        # A prompt received mid-jump has already started. Keep its clock
        # while the head tilt begins from the grounded neutral position.
        bubble = tick%BUBBLE_FRAMES
        if self.early_bubble is not None:
            bubble = bubble_index(now-self.early_bubble)-notice
        return Pose(action, frame=lid, gaze=gaze, notice=notice, bubble=bubble,
                    grip=grip, wings=wings, tail=tail, stance=stance,
                    compression=round(1.5*(1-cos(held*1.7))))
