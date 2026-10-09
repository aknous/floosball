"""The sim's mirroring, measured the way `bdb_juke.py` measures the NFL's: with the defender in front of the runner
within MIRROR_YARDS, the defender's lateral velocity across the line between them against the runner's lateral
velocity LAG seconds earlier -- correlation, slope, and the lag where it is strongest. NFL (BDB 2021, four weeks):
correlation ~0.8, slope ~0.7, strongest 0.3-0.6 s later. Runs the juke drill (`drills.jukeDrill`), sampled at 0.1 s
like the tracking. Usage: python tools/nfl_reference/sim_mirror.py"""
import collections, math, os, statistics as st, sys
sys.path.insert(0, os.getcwd()); sys.path.insert(0, os.path.join(os.getcwd(), 'tools/viewer'))
import logging; logging.disable(logging.CRITICAL)
import field_state as FS
import drills as D

MIRROR_YARDS = 6.0
RUN_MIN = 3.0
LAGS = tuple(range(0, 11))
orig = FS.FieldState.step
series = []


def step(self, *a, **k):
    out = orig(self, *a, **k)
    if True:                                                 # every step; bucketed to tenths below
        rb = self.get('rb')
        d = next(iter(self.side(FS.DEFENSE)), None)
        if rb is not None and d is not None:
            series.append((round(self.clock, 2), rb.x, rb.y, rb.vxs, rb.vys, d.x, d.y, d.vxs, d.vys))
    return out


FS.FieldState.step = step
mirror = collections.defaultdict(list)
for i in range(len(D.jukeConfigs())):
    series.clear()
    D.jukeDrill(i)
    # one sample per tenth of a second
    byT = {}
    for row in series:
        byT.setdefault(int(row[0] * 10 + 1e-9) / 10.0, row)   # the first step in each tenth, like 10 Hz tracking
    ts = sorted(byT)
    for n, t in enumerate(ts):
        _, x, y, vx, vy, dx, dy, dvx, dvy = byT[t]
        sp = math.hypot(vx, vy)
        dd = math.hypot(x - dx, y - dy)
        if sp < RUN_MIN or dd < 1e-6 or dd > MIRROR_YARDS:
            continue
        hx, hy = vx / sp, vy / sp
        if ((dx - x) * hx + (dy - y) * hy) / dd < math.cos(math.radians(60)):
            continue                                        # in front of him
        ux, uy = (x - dx) / dd, (y - dy) / dd
        nx, ny = -uy, ux
        dlat = dvx * nx + dvy * ny
        for lag in LAGS:
            if n - lag >= 0:
                _, _, _, cvx, cvy, _, _, _, _ = byT[ts[n - lag]]
                mirror[lag].append((cvx * nx + cvy * ny, dlat))
print('== the sim\'s mirroring (juke drill), defender in front within %.0f yd' % MIRROR_YARDS)
for lag in LAGS:
    pts = mirror[lag]
    if len(pts) < 10:
        continue
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    mx, my = st.mean(xs), st.mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    syy = sum((y - my) ** 2 for y in ys)
    r = sxy / math.sqrt(sxx * syy) if sxx > 0 and syy > 0 else 0.0
    print('   lag %.1f s: n %4d  correlation %+.2f  slope %+.2f' % (lag / 10.0, len(pts), r, sxy / sxx if sxx else 0))
