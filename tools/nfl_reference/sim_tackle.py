"""The sim's tackles on a caught pass, measured the way `bdb_tackle.py` measures the NFL's.

Static-harness dropbacks (`realroster_check.buildPass`). Every time a defender gets his shot at the
carrier (`contestCarrier` reaching a wrap or a dive) the geometry is recorded at the moment of contact;
the tackler's last attempt before the whistle is the one reported, which is the sim's version of the
NFL's "frame before his own arrival". Same measures: distance centre to centre, bearing from the
carrier's heading (0 = in his path, 180 = dead behind), speeds, and closing speed (negative = the
carrier pulling away). Dives are split out, since the NFL has no label for them.
Usage: python tools/nfl_reference/sim_tackle.py N [FLAG=0|1 ...]  (run from the repo root)"""
import collections, logging, math, os, random, statistics as st, sys
sys.path.insert(0, '.')
logging.disable(50)
import field_state as FS, initiative as I, realroster_check as RC
RC.VERBOSE = False

args = [a for a in sys.argv[1:] if '=' not in a]
n = int(args[0]) if args else 400
for kv in (a for a in sys.argv[1:] if '=' in a):
    k, v = kv.split('=')
    setattr(I if hasattr(I, k) and not hasattr(FS, k) else FS, k, v not in ('0', 'False'))

attempts = {}                                   # slot -> (geometry, kind) for the current play


def geometry(a, rb):
    dx, dy = a.x - rb.x, a.y - rb.y
    d = math.hypot(dx, dy) or 1e-9
    cs = math.hypot(rb.vxs, rb.vys)
    bearing = 0.0
    if cs > 0.5:
        bearing = math.degrees(math.acos(max(-1.0, min(1.0, (dx * rb.vxs + dy * rb.vys) / (d * cs)))))
    closing = -((a.vxs - rb.vxs) * dx + (a.vys - rb.vys) * dy) / d
    return d, bearing, cs, math.hypot(a.vxs, a.vys), closing


realCollide, realTrip = FS.collide, FS.tripOdds


def collideSpy(a, rb, *x, **kw):
    attempts[a.slot] = (geometry(a, rb), 'wrap')
    return realCollide(a, rb, *x, **kw)


def tripSpy(a, rb, *x, **kw):
    attempts[a.slot] = (geometry(a, rb), 'dive')
    return realTrip(a, rb, *x, **kw)


FS.collide, FS.tripOdds = collideSpy, tripSpy

rows = []
for i in range(n):
    rng = random.Random(6600001 + i)
    of, d, con, dep, _r, _q = RC.buildPass(rng)
    attempts.clear()
    o = I.resolve(of, d, con, dep, rng)
    t = o.get('tackledBy') if o['outcome'] == 'complete' else None
    if t and t in attempts:
        rows.append(attempts[t])


def pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, int(q * len(v)))]


print('caught passes ending in a tackle: %d  (by a dive %.0f%%)' % (len(rows), 100 * sum(k == 'dive' for _, k in rows) / max(1, len(rows))))
g = [r for r, _ in rows]
d = [x[0] for x in g]
b = [x[1] for x in g]
print('THE TACKLER AT CONTACT')
print('  distance  p10 %.2f  p50 %.2f  p90 %.2f' % (pct(d, .1), pct(d, .5), pct(d, .9)))
print('  bearing   in front (<60) %.0f%%  side (60-120) %.0f%%  behind (>120) %.0f%%' % (
    100 * sum(x < 60 for x in b) / len(b), 100 * sum(60 <= x <= 120 for x in b) / len(b), 100 * sum(x > 120 for x in b) / len(b)))
for name, sel in (('front', lambda x: x < 60), ('side', lambda x: 60 <= x <= 120), ('behind', lambda x: x > 120)):
    sub = [(r, k) for r, k in rows if sel(r[1])]
    if sub:
        s = [r for r, _ in sub]
        print('    %-6s n=%3d  dist p50 %.2f  carrier %.1f yd/s  tackler %.1f yd/s  closing p50 %.2f  pulling away %.0f%%  dives %.0f%%' % (
            name, len(s), st.median(x[0] for x in s), st.median(x[2] for x in s), st.median(x[3] for x in s),
            st.median(x[4] for x in s), 100 * sum(x[4] < 0 for x in s) / len(s), 100 * sum(k == 'dive' for _, k in sub) / len(sub)))
