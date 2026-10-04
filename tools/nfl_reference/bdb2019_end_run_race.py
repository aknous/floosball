"""NFL Big Data Bowl 2019: an end run after the line -- which way the back runs, and where the chase comes from.

Reference only (licensed; main checkout data/datasets). For end runs (`bdb2019_end_runs.py`'s selection), from the moment
the carrier crosses the line of scrimmage:
  * his heading every half second (0 = straight up the field, 90 = straight at his sideline, <0 = back inside);
  * at the crossing, the three nearest defenders: where each is (outside/inside him, in front/behind) and which way he is
    running (his heading on the same scale, and how much of his speed is toward the sideline the back is going to).
Usage: python tools/nfl_reference/bdb2019_end_run_race.py [games]"""
import collections, glob, math, os, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bdb2019_end_runs as E


def vel(fr, ids, i, who):
    a, b = ids[max(0, i - 1)], ids[min(len(ids) - 1, i + 1)]
    if who not in fr[a] or who not in fr[b] or a == b:
        return 0.0, 0.0
    dt = (b - a) * 0.1
    return (fr[b][who][0] - fr[a][who][0]) / dt, (fr[b][who][1] - fr[a][who][1]) / dt


def heading(vx, vy, sx, out):
    """0 = up the field, 90 = toward his sideline, negative = back inside."""
    return math.degrees(math.atan2(out * vy, sx * vx))


def measure(p, fr):
    ids = sorted(fr)
    ev = {}
    for f in ids:
        for v in fr[f].values():
            if v[3] not in ('NA', ''):
                ev.setdefault(v[3], f)
    snap, hand = ev.get('ball_snap'), ev.get('handoff')
    if snap is None or hand is None or 'ball' not in fr[snap]:
        return None
    end = min((ev[e] for e in ('tackle', 'out_of_bounds', 'touchdown') if e in ev), default=ids[-1])
    ball = fr[snap]['ball']
    off = [v for k, v in fr[snap].items() if k != 'ball' and v[2] == p['side']]
    sx = 1.0 if st.mean(v[0] for v in off) < ball[0] else -1.0
    los = ball[0]
    f2 = min(ids, key=lambda f: abs(f - (hand + 3)))
    b2 = fr[f2].get('ball')
    if b2 is None:
        return None
    car = min((k for k, v in fr[f2].items() if k != 'ball' and v[2] == p['side']),
              key=lambda k: math.hypot(fr[f2][k][0] - b2[0], fr[f2][k][1] - b2[1]))
    span = [f for f in ids if hand <= f <= end and car in fr[f]]
    if len(span) < 4:
        return None
    out = 1.0 if fr[span[-1]][car][1] >= fr[span[0]][car][1] else -1.0
    cross = next((f for f in span if sx * (fr[f][car][0] - los) > 0.0), None)
    if cross is None:
        return None
    ci = ids.index(cross)
    heads = {}
    for k in range(0, 6):
        f = cross + 5 * k
        if f > end or f not in fr or car not in fr[f]:
            break
        vx, vy = vel(fr, ids, ids.index(f), car)
        if math.hypot(vx, vy) > 1.0:
            heads[k * 0.5] = heading(vx, vy, sx, out)
    cx, cy = fr[cross][car][0], fr[cross][car][1]
    cvx, cvy = vel(fr, ids, ci, car)
    near = sorted(((k, v) for k, v in fr[cross].items() if k != 'ball' and v[2] != p['side']),
                  key=lambda kv: math.hypot(kv[1][0] - cx, kv[1][1] - cy))[:3]
    chase = []
    for k, v in near:
        dvx, dvy = vel(fr, ids, ci, k)
        chase.append({'dist': math.hypot(v[0] - cx, v[1] - cy),
                      'outside': out * (v[1] - cy) > 0.0, 'ahead': sx * (v[0] - cx) > 0.0,
                      'head': heading(dvx, dvy, sx, out) if math.hypot(dvx, dvy) > 1.0 else None,
                      'toLine': out * dvy})
    return dict(yards=p['yards'], oob=p['oob'] or ('out_of_bounds' in ev), heads=heads, chase=chase,
                carHead=heading(cvx, cvy, sx, out), carToLine=out * cvy,
                toLineAtCross=(E.WIDTH - cy) if out > 0 else cy,
                wideAtCross=out * (cy - ball[1]), crossSecs=(cross - snap) * 0.1)


def main(nGames=999):
    ps = {k: v for k, v in E.plays().items() if v['gap'] == 'end'}
    rows = []
    for path in sorted(glob.glob(os.path.join(E.D, 'tracking_gameId_*.csv')))[:nGames]:
        gid = os.path.basename(path)[16:26]
        wanted = {k for k in ps if k[0] == gid}
        if not wanted:
            continue
        for k, fr in E.track(path, wanted).items():
            m = measure(ps[k], fr)
            if m is not None:
                rows.append(m)
    report(rows, 'NFL end runs')


def report(rows, label):
    q = lambda v, p: sorted(v)[min(len(v) - 1, int(p * len(v)))] if v else float('nan')
    print('%s: %d crossed the line' % (label, len(rows)))
    print('  yards to his sideline as he crosses: p25 %.1f  p50 %.1f  p75 %.1f' % tuple(
        q([r['toLineAtCross'] for r in rows], p) for p in (.25, .5, .75)))
    if all('wideAtCross' in r for r in rows):
        print('  as he crosses: yards outside where the ball was snapped p25 %.1f p50 %.1f p75 %.1f; seconds after the snap p50 %.2f' % (
            q([r['wideAtCross'] for r in rows], .25), q([r['wideAtCross'] for r in rows], .5),
            q([r['wideAtCross'] for r in rows], .75), q([r['crossSecs'] for r in rows], .5)))
    print('  his heading after crossing (0 = upfield, 90 = at his sideline):')
    for t in (0.0, 0.5, 1.0, 1.5, 2.0):
        h = [r['heads'][t] for r in rows if t in r['heads']]
        if h:
            print('    +%.1f s  n %3d  p25 %5.0f  p50 %5.0f  p75 %5.0f   still going out (>20) %.0f%%' % (
                t, len(h), q(h, .25), q(h, .5), q(h, .75), 100.0 * sum(x > 20 for x in h) / len(h)))
    for lab, sel in (('out of bounds', [r for r in rows if r['oob']]), ('in bounds', [r for r in rows if not r['oob']])):
        h = [r['heads'][1.0] for r in sel if 1.0 in r['heads']]
        if h:
            print('    %s: heading +1.0 s p50 %.0f (n %d)' % (lab, q(h, .5), len(h)))
    ch = [c for r in rows for c in r['chase']]
    print('  the 3 nearest defenders as he crosses (n %d): within %.1f yds p50' % (len(ch), q([c['dist'] for c in ch], .5)))
    cnt = collections.Counter(('outside' if c['outside'] else 'inside') + ', ' + ('in front' if c['ahead'] else 'behind')
                              for c in ch)
    for k, n in cnt.most_common():
        hs = [c['head'] for c in ch if (('outside' if c['outside'] else 'inside') + ', ' +
                                        ('in front' if c['ahead'] else 'behind')) == k and c['head'] is not None]
        tl = [c['toLine'] for c in ch if (('outside' if c['outside'] else 'inside') + ', ' +
                                          ('in front' if c['ahead'] else 'behind')) == k]
        print('    %-20s %4.0f%%  his heading p50 %5.0f  speed toward the sideline p50 %.1f yd/s' % (
            k, 100.0 * n / len(ch), q(hs, .5), q(tl, .5)))
    print('  the back as he crosses: heading p50 %.0f, speed toward the sideline p50 %.1f yd/s' % (
        q([r['carHead'] for r in rows], .5), q([r['carToLine'] for r in rows], .5)))


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 999)
