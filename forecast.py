"""The forecast: how soon can a man be at a spot.

`PLAYER_SKILLS_DESIGN.md`, layer 3. Every decision on a football field is a race -- the runner choosing a cut, the
tackler choosing his speed, the blocker choosing whom to take, the pursuer choosing his angle -- and the engine answered
that question four different ways (`field_state._contactTime`, `interceptSpot` / `pursuitSpot`, `timeToCover`,
`raceToHisPath`), each with a different idea of what a man's body can do. This is one answer, built from the same
physics the movement uses (`field_state.Actor.moveToward` / `_withinGrip`):

  * he WANTS his velocity pointed at the spot at his top speed;
  * the part of that change that adds speed along his line is his LAUNCH, fading to nothing at top speed
    (`a = a0 * (1 - v / top)`); the part that brakes him or turns him is his GRIP; one budget for both;
  * and until he can REACT to whatever he is answering, he holds the line he is on.

Two implementations of the one answer:

  * `simulate` steps a point mass through those legs at the engine's own step, under a family of steering laws a man
    can actually run (`REFERENCE_LAWS`: straight at it, braking onto it, picking a line, bending at speed, holding his
    speed down while he turns), and takes the soonest. It is the truth by construction -- the stepped legs match a real
    actor on the field to 0.01 s at p90 -- and costs ~100x the closed form.
  * `reachTime` answers it in closed form, as the soonest of the same kinds of plan (bend, stop and go, brake and turn,
    plant and drive), and is what the skills call. ~25 us a call.

⚠️ "HOW SOON HE COULD" IS A QUESTION ABOUT STEERING, NOT ONLY ABOUT LEGS. The engine's one steering law (aim at the
spot every step) is pure pursuit, and a fast man with the spot inside his turning circle orbits it -- so the reference
had to learn the laws a player actually uses (and each of them is something `moveToward` can execute, given the right
aim). Each time it learned one the reference got faster, and the closed form had to learn the matching plan. When the
skills steer, they should steer by the plan that won, or the forecast promises a cut the body never makes.

Measured (`tools/forecast_check.py 2000 7`): closed form against reference p50 +0.03 s, p90 |error| 0.18 s, leaning
slightly LATE for fast men turning hard (p90 0.43 s above 5 yd/s) -- conservative, the safe side for a race.

`tools/forecast_check.py` is the forecast's own drill: thousands of random states, the closed form against the
simulation and the simulation against a real actor moving on a field.

Pure math, no imports from the engine: a caller builds a `Mover` from a player (`field_state.moverOf`), so this module
can be tested, and reasoned about, on its own.
"""
import math
from dataclasses import dataclass
from typing import Callable, Optional, Tuple

STEP = 0.0625          # the engine's physics step (`field_state.STEP_SECONDS`)
HORIZON = 8.0          # seconds past which nobody is asked to be anywhere


@dataclass
class Mover:
    """A man as the forecast sees him: where he is, how he is moving, and what his body can do."""
    x: float
    y: float
    vx: float               # yards per second
    vy: float
    top: float              # top speed, yd/s
    launch: float           # yd/s^2 off a standstill (`field_state.launchOf`), fading to 0 at top speed
    grip: float             # yd/s^2 his planted foot can brake or turn him by (`field_state.gripOf`)
    reaction: float = 0.0   # seconds he holds his line before he can answer something new
    # ── his hips (`field_state` facing layer). None: no facing model, he runs as if his hips always follow his feet.
    fx: Optional[float] = None          # which way he faces (unit vector)
    fy: Optional[float] = None
    held: bool = False                  # his job holds his hips there (a backpedal, a shuffle, a drop)
    turnRate: float = 2.0 * math.pi     # radians a second his hips come round (`turnRateOf`)
    facingBack: float = 0.60            # share of his top speed running straight behind his facing (`FACING_BACKWARD`)
    facingLateral: float = 0.75         # ...and square to it (`FACING_LATERAL`)
    backLaunch: float = 0.75            # share of his launch driving straight behind his facing (`BACKWARD_LAUNCH_SHARE`)
    # ── his grip fades with speed (`field_state.gripAt`); 0 = the same grip at any speed
    gripFade: float = 0.0
    gripFadeFrom: float = 4.0
    gripFadeTo: float = 9.0
    # ── how much of his grip he is willing to use (`Actor.push`, balance): 0.85 is the careful man who never slips,
    # 1.0 all-out. ⚠️ The forecast answers as if he KEEPS HIS FEET: an all-out time is the soonest he can be there if
    # the slip does not come, not a promise that it will not (`field_state.BALANCE_*` decides that)
    push: float = 1.0

    def gripAt(self, speed: float) -> float:
        t = max(0.0, min(1.0, (speed - self.gripFadeFrom) / max(1e-6, self.gripFadeTo - self.gripFadeFrom)))
        return self.grip * (1.0 - self.gripFade * t) * max(0.05, min(1.0, self.push))

    @property
    def speed(self) -> float:
        return math.hypot(self.vx, self.vy)

    @property
    def hasHips(self) -> bool:
        return self.fx is not None and self.fy is not None


def facingFactor(m: Mover, cosAngle: float) -> float:
    """Share of his top speed with his facing this far off where he is going (`field_state.facingFactor`)."""
    exp = math.log((m.facingLateral - m.facingBack) / (1.0 - m.facingBack)) / math.log(0.5)
    t = max(0.0, min(1.0, (cosAngle + 1.0) * 0.5))
    return m.facingBack + (1.0 - m.facingBack) * t ** exp


def launchShare(m: Mover, fx, fy, ux, uy) -> float:
    """How much of his launch drives him along (ux, uy) facing (fx, fy) (`Actor._launchShare`)."""
    if fx is None:
        return 1.0
    back = -(fx * ux + fy * uy)
    return 1.0 - (1.0 - m.backLaunch) * back if back > 0.0 else 1.0


# ── the truth: step the control law ───────────────────────────────────────────

def _legs(vx, vy, ux, uy, cap, launch, grip, dt, top=None, share=None):
    """One step's change of velocity toward running (ux, uy) at `cap`: `Actor._withinGrip`, exactly (the launch fades
    against his TOP speed whatever the cap)."""
    top = cap if top is None else top
    dvx, dvy = ux * cap - vx, uy * cap - vy
    sp = math.hypot(vx, vy)
    g = (grip(sp) if callable(grip) else grip) * dt
    a = launch * max(0.0, 1.0 - sp / max(0.1, top)) * dt
    if sp < 1e-6:
        n = math.hypot(dvx, dvy)
        if share is not None and n > 1e-9:
            a *= share(dvx / n, dvy / n)
        return (dvx / n * a, dvy / n * a) if n > a else (dvx, dvy)
    ex, ey = vx / sp, vy / sp
    if share is not None:
        a *= share(ex, ey)
    along = dvx * ex + dvy * ey
    px, py = dvx - along * ex, dvy - along * ey
    along = min(along, a) if along > 0.0 else max(along, -g)
    pn = math.hypot(px, py)
    if pn > g:
        px, py = px / pn * g, py / pn * g
    rx, ry = along * ex + px, along * ey + py
    n = math.hypot(rx, ry)
    budget = max(g, a)
    if n > budget:
        rx, ry = rx / n * budget, ry / n * budget
    return rx, ry


REFERENCE_LAWS = ('through', 'arrive', 'line', 'bend', 'cap0.7', 'cap0.4')


def simulate(m: Mover, px: float, py: float, within: float = 0.0, reaction: Optional[float] = None,
             dt: float = STEP, horizon: float = HORIZON, mode: str = 'best', hips: str = 'open') -> Optional[float]:
    """Seconds until he is within `within` of (px, py), stepping the engine's own control law; None past `horizon`.

    For `reaction` seconds (default his own) he holds the velocity he has, then goes for the spot -- `mode`:
    'through' runs at it at full speed (`moveToward(arrive=False)`), 'arrive' brakes so he could stop on it
    (`arrive=True`: no faster than `sqrt(2 grip d)`), 'line' picks the line to the spot when he can first answer and
    runs it (`moveToward` aimed at a point far along that line), 'bend' turns toward it as tightly as his grip allows
    without braking (each step aimed just far enough off his heading that the whole push is sideways), 'cap0.7' /
    'cap0.4' run at it with his speed held under that share of what he started with -- braking WHILE he turns, which
    spirals a fast man in on a spot behind him far sooner than braking first -- and 'best' is the soonest of them.

    ⚠️ THE QUESTION IS HOW SOON HE COULD, AND ONE STEERING LAW DOES NOT ANSWER IT. Run through at full speed, a man
    aimed at a spot close beside him overshoots, swings round and orbits it -- measured, 5-7 seconds to come within a
    body's width of a spot a sane player reaches in two, by slowing down. The engine has both laws; the soonest he
    could be there is the better of them.

    ⚠️ AND BOTH OF THOSE RE-AIM EVERY STEP, which is pure pursuit: a fast man with the spot inside his turning circle
    chases a bearing that swings faster than he can turn and goes round it. Picking a line and running it -- grip
    taking out the speed across the line while he keeps the speed along it -- gets him there, measured, up to twice as
    soon. That is the cut a defender makes onto an angle, and the engine's legs can already run it."""
    if hips == 'best':
        runs = [simulate(m, px, py, within, reaction, dt, horizon, mode, h) for h in ('held', 'open')]
        return min((v for v in runs if v is not None), default=None)
    if mode == 'best':
        runs = [simulate(m, px, py, within, reaction, dt, horizon, k, hips) for k in REFERENCE_LAWS]
        return min((v for v in runs if v is not None), default=None)
    # ⚠️ HIPS, as the engine moves them (`Actor.moveToward` / `_place`): HELD, his facing stays where his job holds it
    # and caps his top speed by the angle to where he is going; OPEN, his job has let go, the cap is gone and his
    # facing comes round toward where he is going at his turn rate. Either way, launching behind his facing is weaker.
    held = m.hasHips and hips == 'held'
    fx, fy = (m.fx, m.fy) if m.hasHips else (None, None)
    share = (lambda ux, uy: launchShare(m, fx, fy, ux, uy)) if m.hasHips else None
    react = m.reaction if reaction is None else reaction
    x, y, vx, vy = m.x, m.y, m.vx, m.vy
    t = 0.0
    lineAim = None
    capShare = float(mode[3:]) if mode.startswith('cap') else None
    startSpeed = math.hypot(vx, vy)
    while t < horizon:
        if math.hypot(px - x, py - y) <= within:
            return t
        if t >= react - 1e-9:
            if mode == 'line':
                if lineAim is None:
                    d0 = math.hypot(px - x, py - y) or 1e-9
                    lineAim = ((px - x) / d0, (py - y) / d0)
                dx, dy = px + lineAim[0] * 50.0 - x, py + lineAim[1] * 50.0 - y   # the line THROUGH the spot
            else:
                dx, dy = px - x, py - y
            sp0 = math.hypot(vx, vy)
            if mode == 'bend' and sp0 > 1e-6:
                hx, hy = vx / sp0, vy / sp0
                want = math.atan2(hx * dy - hy * dx, hx * dx + hy * dy)
                gNow = m.gripAt(sp0)
                phi = max(math.acos(min(1.0, sp0 / m.top)), math.asin(min(1.0, gNow * dt / m.top)))
                # all sideways until he is pointed at it (within a step's worth of turn): building speed earlier
                # shares the push and widens the arc
                if abs(want) > max(gNow * dt / max(0.5, sp0), 0.02):
                    a = phi if want > 0 else -phi
                    dx, dy = hx * math.cos(a) - hy * math.sin(a), hx * math.sin(a) + hy * math.cos(a)
            d = math.hypot(dx, dy) or 1e-9
            if mode == 'arrive':
                cap = min(m.top, math.sqrt(2.0 * m.gripAt(math.hypot(vx, vy)) * d))
            elif capShare is not None:
                cap = max(0.5, capShare * startSpeed)
            else:
                cap = m.top
            if held:
                cap = min(cap, m.top * facingFactor(m, fx * dx / d + fy * dy / d))
            ddx, ddy = _legs(vx, vy, dx / d, dy / d, cap, m.launch, m.gripAt, dt, m.top, share)
            vx, vy = vx + ddx, vy + ddy
            # ⚠️ NO CLIP: speed over the cap bleeds off at his grip, as the engine's free feet now do (`capBleeds`)
        if m.hasHips and not held and t >= react - 1e-9 and math.hypot(vx, vy) > 1e-6:
            # ⚠️ his hips follow his FEET -- the way he is actually moving, not where he is aiming (`Actor._place`
            # turns them toward the displacement); aimed at the spot instead, a man still carrying speed the other way
            # turned his hips five times too fast and the reference ran 0.06 s off the real actor
            fa, wa = math.atan2(fy, fx), math.atan2(vy, vx)
            diff = (wa - fa + math.pi) % (2.0 * math.pi) - math.pi
            fa += max(-m.turnRate * dt, min(m.turnRate * dt, diff))
            fx, fy = math.cos(fa), math.sin(fa)
        nx, ny = x + vx * dt, y + vy * dt
        # swept: did he pass within reach during the step
        sx, sy = nx - x, ny - y
        ss = sx * sx + sy * sy
        if ss > 1e-12:
            k = max(0.0, min(1.0, ((px - x) * sx + (py - y) * sy) / ss))
            if math.hypot(x + k * sx - px, y + k * sy - py) <= within:
                return t + k * dt
        x, y = nx, ny
        t += dt
    return None


# ── the answer the skills ask: closed form ────────────────────────────────────

def _launchDistance(t, s, top, k):
    """Ground covered in `t` running straight from speed `s` under `a = a0 * (1 - v / top)` (k = a0 / top)."""
    if k < 1e-9:
        return s * t
    return top * t - (top - s) * (1.0 - math.exp(-k * t)) / k


def _launchTime(dist, s, top, launch):
    """Seconds to cover `dist` running straight from speed `s` -- the inverse of `_launchDistance`, by Newton."""
    if dist <= 0.0:
        return 0.0
    s = min(max(0.0, s), top)
    k = launch / max(0.1, top)
    t = dist / max(0.5, 0.5 * (s + top))
    for _ in range(12):
        f = _launchDistance(t, s, top, k) - dist
        v = top - (top - s) * math.exp(-k * t)
        if v < 1e-6:
            t += 0.05
            continue
        step = f / v
        t -= step
        if t < 0.0:
            t = 1e-3
        if abs(step) < 1e-4:
            break
    return t


BRAKE_SHARES = (1.0, 0.0)             # bend at the speed he has, or stop and go (in between is plant and drive)
DRIVE_SHARES = (None, 0.5)            # plant and drive toward: flat out (None), or half the speed he has


def _sweep(a):
    """An angle swept forward, in [0, 2 pi). ⚠️ A spot dead ahead sweeps ZERO, and rounding can land that a hair under
    zero, which a plain modulo wraps to a full loop -- so anything within a hair of 2 pi is zero."""
    a = a % (2.0 * math.pi)
    return 0.0 if a > 2.0 * math.pi - 1e-9 else a


def _bendThenRun(x, y, ex, ey, s, px, py, within, g, top, launch):
    """At speed `s` heading (ex, ey): bend toward the spot on the circle his grip holds at that speed (radius s^2 / g),
    leave it on the tangent that points at the spot, and run. None if the spot is inside that circle.

    Exact geometry, any angle: past a right angle this is a man looping round at speed rather than stopping, which
    for a fast man going the wrong way is often the sooner of the two."""
    dx, dy = px - x, py - y
    L = math.hypot(dx, dy)
    if L <= within:
        return 0.0
    if s < 1e-6:
        return _launchTime(L - within, 0.0, top, launch)
    side = 1.0 if ex * dy - ey * dx >= 0.0 else -1.0               # turn toward the spot (+1 left)
    R = s * s / g
    cx, cy = x - ey * side * R, y + ex * side * R                    # centre of the circle
    d = math.hypot(px - cx, py - cy)
    psi = math.atan2(py - cy, px - cx)
    beta0 = math.atan2(y - cy, x - cx)
    best = None
    # the arc itself may bring him within reach -- a spot right beside a fast man, or just inside his circle
    if d > 1e-9:
        c = (R * R + d * d - within * within) / (2.0 * R * d)
        if c <= 1.0:
            delta = math.acos(max(-1.0, c))
            sweep = _sweep((psi - side * delta - beta0) * side)
            best = R * sweep / s
    if d >= R:
        alpha = math.acos(min(1.0, R / d))
        gamma = psi - side * alpha                                   # where he leaves the circle
        sweep = _sweep((gamma - beta0) * side)
        straight = math.sqrt(max(0.0, d * d - R * R)) - within
        t = R * sweep / s + (_launchTime(straight, s, top, launch) if straight > 0.0 else 0.0)
        if best is None or t < best:
            best = t
    return best                                                      # None: inside the circle, and it never comes near


def _plans(x, y, vx, vy, px, py, within, g, top, launch, turnAtOnce=True):
    """Soonest of bend / brake-then-bend / brake-and-turn from this state (no reaction). See `reachTime`."""
    L = math.hypot(px - x, py - y)
    if L <= within:
        return 0.0
    sp = math.hypot(vx, vy)
    if sp < 1e-6:
        return _launchTime(L - within, 0.0, top, launch)
    ex, ey = vx / sp, vy / sp
    best = None
    # straight on: does the line he is on pass within reach? Then he runs it, building speed as he goes
    # ⚠️ this used to coast him at the speed he had (and brake him short of it), which put every spot dead ahead late
    ax = (px - x) * ex + (py - y) * ey
    lat = abs((py - y) * ex - (px - x) * ey)
    if ax > 0.0 and lat <= within:
        far = ax - math.sqrt(within * within - lat * lat)            # first point on his line within reach
        if far <= 0.0:
            return 0.0
        best = _launchTime(far, sp, top, launch)
    for share in BRAKE_SHARES:
        s = sp * share
        tb = (sp - s) / g
        db = (sp * sp - s * s) / (2.0 * g)
        t = _bendThenRun(x + ex * db, y + ey * db, ex, ey, s, px, py, within, g, top, launch)
        if t is not None and (best is None or tb + t < best):
            best = tb + t
    if not turnAtOnce:
        return best
    ux, uy = (px - x) / L, (py - y) / L
    along = vx * ux + vy * uy
    perpx, perpy = vx - along * ux, vy - along * uy
    back = min(0.0, along)
    t1 = math.hypot(math.hypot(perpx, perpy), back) / g
    keep = max(0.0, along)
    x2 = x + (perpx + back * ux) * t1 * 0.5 + keep * ux * t1
    y2 = y + (perpy + back * uy) * t1 * 0.5 + keep * uy * t1
    # ⚠️ the drift: he comes out of it running parallel to the line he picked, off it by how far the sideways speed
    # carried him while grip took it out -- so the rest is another bend onto the spot, not a free straight run at it
    rest = _plans(x2, y2, keep * ux, keep * uy, px, py, within, g, top, launch, turnAtOnce=False)
    if rest is not None:
        t = t1 + rest
        if best is None or t < best:
            best = t
    return best


def _coastReach(m: Mover, px: float, py: float, within: float, react: float) -> Optional[float]:
    """The soonest he is within reach while he is still coasting on his line, inside his reaction -- or None.

    ⚠️ THE CLOSED FORM USED TO ASK ONLY WHERE THE COAST ENDS. A defender whose current line runs across the spot passes
    within reach of it before he can react to anything, and the plans (which all start from the end of the coast) never
    saw it: in the Drill Room a carrier was told a line was clear that ran straight through the defender's path, and
    was tackled on it a step later. The stepped reference always checked the coast; now the closed form does."""
    dx, dy = m.x - px, m.y - py
    c = dx * dx + dy * dy - within * within
    if c <= 0.0:
        return 0.0
    a = m.vx * m.vx + m.vy * m.vy
    if a < 1e-12 or react <= 0.0:
        return None
    b = 2.0 * (m.vx * dx + m.vy * dy)
    disc = b * b - 4.0 * a * c
    if disc < 0.0:
        return None
    t = (-b - math.sqrt(disc)) / (2.0 * a)
    return t if 0.0 <= t <= react else None


def plainlyOutOfReach(m: Mover, px: float, py: float, within: float, t: float) -> bool:
    """True when (px, py) is plainly too far for him to be within `within` of it by `t` -- the quick, exact half of
    `canReachBy`. False means only that the full calculation is needed."""
    sp = math.hypot(m.vx, m.vy)
    react = m.reaction
    if t < react:
        return math.hypot(px - m.x, py - m.y) - within > sp * max(0.0, t) + 1e-9
    vmax = max(m.top, sp)
    rx, ry = m.x + m.vx * react, m.y + m.vy * react
    sx, sy = rx - m.x, ry - m.y
    ss = sx * sx + sy * sy
    u = 0.0 if ss < 1e-12 else max(0.0, min(1.0, ((px - m.x) * sx + (py - m.y) * sy) / ss))
    return (math.hypot(px - (m.x + sx * u), py - (m.y + sy * u)) > within + 1e-9
            and math.hypot(px - rx, py - ry) - within > vmax * (t - react) + 1e-9)


def canReachBy(m: Mover, px: float, py: float, within: float, t: float) -> bool:
    """`reachTime(m, px, py, within) <= t`, answered at once wherever the point is plainly too far.

    ⚠️ EXACT, NOT AN APPROXIMATION (2026-10-11, the replay scorecard's cost). However he gets there -- holding his line
    through his reaction, bending, braking, planting -- he never moves faster than the faster of the speed he has and his
    top speed, so a point further off than that speed for `t` seconds (plus his reach) is out of his reach by `t`, and
    nothing the plans compute can say otherwise. Nearly every question a line's forecast asks is such a point: profiled,
    `reachTime` was 3.25 million calls in twelve replays with every defender on the field, ~95% of their time."""
    if plainlyOutOfReach(m, px, py, within, t):
        return False
    return reachTime(m, px, py, within) <= t


def reachTime(m: Mover, px: float, py: float, within: float = 0.0, reaction: Optional[float] = None,
              hips: str = 'open') -> float:
    """Seconds until he can be within `within` of (px, py). `hips` matters only for a man with a facing (`Mover.fx`):
    'held' keeps his hips where his job holds them, 'open' lets them go, 'best' is the sooner -- which is the flip
    decision itself (a corner compares the two). See `_reachTime` for the plans.

    HELD: his top speed is capped by the angle between his facing and the line to the spot, and his launch scaled by
    how far behind his facing that line points -- both read once, on that line, which is where he is going.
    OPEN: the plans as for a free man, plus what driving behind his hips costs while they come round: his launch
    is short by `1 - backLaunch` times how far behind him he is driving, averaged over the turn, for as long as the
    turn takes. Small -- ~0.04 s for a full flip at 360 deg/s -- and the tracking agrees: a real flip barely costs
    speed (defensive backs 3.9 -> 3.7 -> 3.9 yd/s through it, `bdb_hips.py`)."""
    coast = _coastReach(m, px, py, within, m.reaction if reaction is None else reaction)
    if coast is not None:
        return coast
    if not m.hasHips:
        return _reachTime(m, px, py, within, reaction)
    if hips == 'best':
        return min(reachTime(m, px, py, within, reaction, 'held'), reachTime(m, px, py, within, reaction, 'open'))
    react = m.reaction if reaction is None else reaction
    x, y = m.x + m.vx * react, m.y + m.vy * react
    L = math.hypot(px - x, py - y)
    if L <= within:
        return react
    ux, uy = (px - x) / L, (py - y) / L
    cosA = m.fx * ux + m.fy * uy
    if hips == 'held':
        mm = Mover(m.x, m.y, m.vx, m.vy, top=m.top * facingFactor(m, cosA),
                   launch=m.launch * launchShare(m, m.fx, m.fy, ux, uy), grip=m.grip, reaction=m.reaction,
                   gripFade=m.gripFade, gripFadeFrom=m.gripFadeFrom, gripFadeTo=m.gripFadeTo, push=m.push)
        return _reachTime(mm, px, py, within, reaction)
    # the lag that costs him launch is between his hips and his FEET (they follow his travel), so read it against
    # his velocity -- or, standing, against the way he will launch
    sp = m.speed
    if sp > 0.5:
        cosA = (m.fx * m.vx + m.fy * m.vy) / sp
    phi = math.acos(max(-1.0, min(1.0, cosA)))
    lost = 0.0
    if phi > math.pi / 2.0:
        avgShort = (1.0 - m.backLaunch) * (1.0 - math.sin(phi)) / phi
        lost = (phi / max(1e-6, m.turnRate)) * avgShort
    return _reachTime(m, px, py, within, reaction) + lost


def _reachTime(m: Mover, px: float, py: float, within: float = 0.0, reaction: Optional[float] = None) -> float:
    """Seconds until he can be within `within` of (px, py): the soonest of the ways a man gets there.

    His reaction first, on the line he holds. Then the ways to the spot, and a real one takes whichever is soonest:

      * **bend**: swing his velocity round at the speed he has, his grip holding the curve (radius v^2 / grip), and
        come out of it still running;
      * **brake, then bend**: give up some speed so the curve is tight enough (`BRAKE_SHARES`) -- a spot close beside a
        fast man is inside the circle his speed can bend on;
      * **brake and turn at once**: grip takes out every part of his velocity pointing the wrong way, sideways and
        backwards, while he keeps travelling it;
      * **plant and drive**: for a man still carrying speed the wrong way, grip moves his whole velocity straight
        toward the one he wants (running at the spot, flat out) -- braking the old direction and building the new one
        in the same push -- until nothing of it is braking any more; then any of the above from there.

    Each ends with a straight launch to the spot (`_launchTime`).

    ⚠️ PLANT AND DRIVE IS THE CUT, AND IT IS WHY GRIP AND NOT LAUNCH BUILDS HIS SPEED OUT OF ONE. The engine's legs
    (`_withinGrip`) cap only the part of the change ALONG his current heading by his launch; the part across it -- which
    on a hard cut is most of the speed he is building in the new direction -- comes out of his grip, which does not fade
    with speed. Brake-and-turn alone leaves that out and runs him late on every turn past a right angle.

    ⚠️ THE CANDIDATES ARE THE MODEL, not a search for the best fit: each is a way a man can physically get there, and
    the stepped reference (`simulate(mode='best')`) is the better of running through and braking onto the spot."""
    react = m.reaction if reaction is None else reaction
    x, y = m.x + m.vx * react, m.y + m.vy * react
    L = math.hypot(px - x, py - y)
    if L <= within:
        return react
    # ⚠️ the grip he has at the speed he is going, held for the whole plan: a cut is decided at speed, and a man
    # slowing into it gains a little back (`gripAt`), so this leans late, the safe side for a race
    g = max(1e-6, m.gripAt(m.speed))
    best = _plans(x, y, m.vx, m.vy, px, py, within, g, m.top, m.launch)
    # plant and drive -- toward running at the spot flat out, or under control at a share of the speed he has
    for share in DRIVE_SHARES:
        want = m.top if share is None else share * m.speed
        wx, wy = (px - x) / L * want, (py - y) / L * want
        dx, dy = wx - m.vx, wy - m.vy
        n = math.hypot(dx, dy)
        if n < 1e-6:
            continue
        hx, hy = dx / n, dy / n
        # flat out: grip only until nothing of the change is braking (the rest is his launch); controlled: all of it
        tA = (min(n, -(hx * m.vx + hy * m.vy)) if share is None else n) / g
        if tA <= 1e-3:
            continue
        x1 = x + m.vx * tA + 0.5 * hx * g * tA * tA
        y1 = y + m.vy * tA + 0.5 * hy * g * tA * tA
        vx1, vy1 = m.vx + hx * g * tA, m.vy + hy * g * tA
        # did he pass within reach on the way -- along the curve he runs, not its chord: the chord cuts the inside of
        # the bend, which is the side the spot is on, and reads him there early
        ox, oy = x, y
        hit = None
        for i in range(1, 5):
            ti = tA * i / 4.0
            cx, cy = x + m.vx * ti + 0.5 * hx * g * ti * ti, y + m.vy * ti + 0.5 * hy * g * ti * ti
            sx, sy = cx - ox, cy - oy
            ss = sx * sx + sy * sy
            if ss > 1e-12:
                k = max(0.0, min(1.0, ((px - ox) * sx + (py - oy) * sy) / ss))
                if math.hypot(ox + k * sx - px, oy + k * sy - py) <= within:
                    hit = tA * (i - 1 + k) / 4.0
                    break
            ox, oy = cx, cy
        t = hit if hit is not None else tA + _plans(x1, y1, vx1, vy1, px, py, within, g, m.top, m.launch)
        if t < best:
            best = t
    return react + best


def interceptTime(m: Mover, path: Callable[[float], Tuple[float, float]], within: float = 0.0,
                  reaction: Optional[float] = None, horizon: float = HORIZON, step: float = 0.05,
                  hips: str = 'open') -> Optional[float]:
    """The soonest t at which he can be within `within` of `path(t)` -- a man moving on a known path -- or None.

    Walks t forward until he can be there by then, then narrows it down. `reachTime` rises far more slowly than t for
    a man who can catch the path at all, so the first crossing is the meeting."""
    t = 0.0
    prev = None
    # ⚠️ THE QUICK NO FIRST (2026-10-13, the Tackle skill's cost): most of the path is plainly out of his reach, and the
    # full plans were run at every step of it. Exact: the same bound `canReachBy` uses, so it changes no answer.
    quick = reaction is None or abs(reaction - m.reaction) < 1e-12
    while t <= horizon:
        p = path(t)
        if quick and plainlyOutOfReach(m, p[0], p[1], within, t):
            prev = t
            t += step
            continue
        if reachTime(m, p[0], p[1], within, reaction, hips) <= t:
            if prev is None:
                return t
            lo, hi = prev, t
            for _ in range(10):
                mid = 0.5 * (lo + hi)
                q = path(mid)
                if reachTime(m, q[0], q[1], within, reaction, hips) <= mid:
                    hi = mid
                else:
                    lo = mid
            return hi
        prev = t
        t += step
    return None
