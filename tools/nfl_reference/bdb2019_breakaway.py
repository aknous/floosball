"""A run once it is loose -- NFL designed runs (Big Data Bowl 2019, 2017 weeks 1-6, every player tracked, licensed, local
reference only) against the sim, measured the same way (owner, 2026-11-03: the sim's 20+ yard runs score ~45% of the time,
the NFL's ~18%, *"look at the pursuit on breakaways first"*).

LOOSE is the first moment the carrier is `LOOSE` yards past the line. From there: how far the run went on (the share
reaching 20 / 30 / 40 / 60 yd past the line, of runs with `ROOM` yards or more to the goal line at the snap), and at that
moment and one second on, the carrier's speed and the defenders round him -- the nearest, how many within 5 yd, how many
still in front of him, the fastest of the three nearest -- and at the end of the run, the man who ended it: in front of him
(within 45 deg of his path), from the side, or from behind (135+ deg).
Usage: python tools/nfl_reference/bdb2019_breakaway.py nfl [games] | sim [carries] [seed]   (run from the repo root)"""
import collections, glob, math, os, random, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
LOOSE = 10.0
ROOM = 50.0
MARKS = (20, 30, 40, 60)


def _look(cx, cy, cvx, cvy, defs, sx):
    """At one moment: carrier speed, nearest defender, men within 5 yd, men in front of him, fastest of the 3 nearest,
    and the mean closing speed of the 3 nearest (positive = closing)."""
    cs = math.hypot(cvx, cvy)
    near = sorted(defs, key=lambda d: math.hypot(d[0] - cx, d[1] - cy))
    d0 = math.hypot(near[0][0] - cx, near[0][1] - cy) if near else 99.0
    ahead = sum(1 for d in defs if (d[0] - cx) * sx > 0.0)
    within5 = sum(1 for d in defs if math.hypot(d[0] - cx, d[1] - cy) <= 5.0)
    fast = max((math.hypot(d[2], d[3]) for d in near[:3]), default=0.0)
    closing = []
    for d in near[:3]:
        dx, dy = cx - d[0], cy - d[1]
        n = math.hypot(dx, dy) or 1e-6
        closing.append(((d[2] - cvx) * dx + (d[3] - cvy) * dy) / n)
    return dict(cs=cs, d0=d0, within5=within5, ahead=ahead, fast=fast, closing=st.mean(closing) if closing else 0.0)


def _side(cx, cy, cvx, cvy, tx, ty):
    cs = math.hypot(cvx, cvy)
    dx, dy = tx - cx, ty - cy
    d = math.hypot(dx, dy) or 1e-6
    if cs < 0.3:
        return None
    a = math.degrees(math.acos(max(-1.0, min(1.0, (dx * cvx + dy * cvy) / (d * cs)))))
    return 'front' if a < 45 else ('behind' if a >= 135 else 'side')


def report(name, rows):
    rows = [r for r in rows if r['room'] >= ROOM]
    loose = [r for r in rows if r.get('at') is not None]
    print('== %s: %d runs with %d+ yd of room | loose (%d yd past the line) %.1f%%' % (
        name, len(rows), ROOM, LOOSE, 100 * len(loose) / max(1, len(rows))))
    if not loose:
        return
    print('  of the loose runs, reaching ' + ', '.join('%d yd %.0f%%' % (m, 100 * sum(1 for r in loose if r['yds'] >= m) / len(loose)) for m in MARKS)
          + ' | gain p50 %.1f' % st.median(r['yds'] for r in loose))
    for k, lbl in (('at', 'when loose'), ('at1', '1 s on')):
        g = [r[k] for r in loose if r.get(k)]
        if g:
            print('  %-10s carrier %.1f yd/s | nearest defender %.1f yd | within 5 yd %.1f | in front of him %.1f | fastest of the 3 nearest %.1f yd/s | closing %.1f yd/s (p50)' % (
                lbl, st.median(x['cs'] for x in g), st.median(x['d0'] for x in g), st.mean(x['within5'] for x in g),
                st.mean(x['ahead'] for x in g), st.median(x['fast'] for x in g), st.median(x['closing'] for x in g)))
    for lbl, f in (('reached 20+', lambda r: r['yds'] >= 20), ('stopped short of 20', lambda r: r['yds'] < 20)):
        g = [r for r in loose if f(r) and r.get('at')]
        if g:
            print('  %-20s %3d: when loose, nearest %.1f yd, %.1f in front of him, carrier %.1f yd/s' % (
                lbl, len(g), st.median(r['at']['d0'] for r in g), st.mean(r['at']['ahead'] for r in g), st.median(r['at']['cs'] for r in g)))
    ended = [r['end'] for r in loose if r.get('end')]
    if ended:
        c = collections.Counter(ended)
        print('  ended by a man in front %d%%, from the side %d%%, from behind %d%%' % tuple(100 * c[k] // len(ended) for k in ('front', 'side', 'behind')))
    long_ = [r for r in loose if r['yds'] >= 20 and r.get('end')]
    if long_:
        c = collections.Counter(r['end'] for r in long_)
        print('  ...of the 20+ yd runs: front %d%%, side %d%%, behind %d%% | out of bounds %d%%' % (
            tuple(100 * c[k] // len(long_) for k in ('front', 'side', 'behind')) + (100 * sum(1 for r in long_ if r.get('oob')) // len(long_),)))


def nfl(nGames=999):
    import bdb2019_end_runs as E
    ps = E.plays()
    rows = []
    for path in sorted(glob.glob(os.path.join(E.D, 'tracking_gameId_*.csv')))[:nGames]:
        gid = os.path.basename(path)[16:26]
        for k, fr in E.track(path, {k for k in ps if k[0] == gid}).items():
            p = ps[k]
            ids = sorted(fr)
            ev = {}
            for f in ids:
                for v in fr[f].values():
                    if v[3] not in ('NA', ''):
                        ev.setdefault(v[3], f)
            snap, hand = ev.get('ball_snap'), ev.get('handoff')
            if snap is None or hand is None or 'ball' not in fr[snap]:
                continue
            end = min((ev[e] for e in ('tackle', 'out_of_bounds', 'touchdown') if e in ev), default=ids[-1])
            side = p['side']
            off = [v for kk, v in fr[snap].items() if kk != 'ball' and v[2] == side]
            los = fr[snap]['ball'][0]
            sx = 1.0 if st.mean(v[0] for v in off) < los else -1.0
            room = (110.0 - los) if sx > 0 else (los - 10.0)
            f2 = min(ids, key=lambda f: abs(f - (hand + 3)))
            b2 = fr[f2].get('ball')
            if b2 is None:
                continue
            car = min((x for x, v in fr[f2].items() if x != 'ball' and v[2] == side),
                      key=lambda x: math.hypot(fr[f2][x][0] - b2[0], fr[f2][x][1] - b2[1]))
            row = {'yds': p['yards'], 'room': room, 'oob': p['oob'], 'at': None}

            def at(f):
                g0 = f - 1
                if car not in fr[f] or g0 not in fr or car not in fr[g0]:
                    return None
                cx, cy = fr[f][car][0], fr[f][car][1]
                cvx, cvy = (cx - fr[g0][car][0]) * 10.0, (cy - fr[g0][car][1]) * 10.0
                defs = [(v[0], v[1], (v[0] - fr[g0][x][0]) * 10.0, (v[1] - fr[g0][x][1]) * 10.0)
                        for x, v in fr[f].items() if x != 'ball' and v[2] != side and x in fr[g0]]
                return _look(cx, cy, cvx, cvy, defs, sx), (cx, cy, cvx, cvy)
            for f in ids:
                if f < hand or f > end or car not in fr[f]:
                    continue
                if (fr[f][car][0] - los) * sx >= LOOSE:
                    a = at(f)
                    if a:
                        row['at'] = a[0]
                        f1 = min(ids, key=lambda g: abs(g - (f + 10)))
                        if f1 <= end:
                            a1 = at(f1)
                            row['at1'] = a1[0] if a1 else None
                    break
            if row['at'] is not None and 'tackle' in ev:
                fe = ev['tackle']
                a = at(fe) if fe in fr else None
                if a:
                    cx, cy, cvx, cvy = a[1]
                    dfs = [(x, v) for x, v in fr[fe].items() if x != 'ball' and v[2] != side]
                    if dfs:
                        x, v = min(dfs, key=lambda xv: math.hypot(xv[1][0] - cx, xv[1][1] - cy))
                        row['end'] = _side(cx, cy, cvx, cvy, v[0], v[1])
            rows.append(row)
    report('NFL', rows)


def sim(n=3000, seed=7):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import realrun_check as RR
    import initiative as I
    import field_state as FS
    rec = {}
    orig = FS.FieldState.step

    def look(self):
        c = self.get(self.ballCarrier)
        defs = [(d.x, d.y, d.vxs, d.vys) for d in self.side(FS.DEFENSE)]
        return _look(c.x, c.y, c.vxs, c.vys, defs, 1.0), c

    def step(self, *a, **k):
        r = orig(self, *a, **k)
        c = self.get(self.ballCarrier) if self.ballCarrier else None
        if c is None or c.side != FS.OFFENSE or self.ballCarrier == 'qb' and 'loose' not in rec:
            return r
        if 'loose' not in rec and c.x - self.los >= LOOSE:
            rec['loose'] = self.clock
            rec['at'] = look(self)[0]
        elif 'loose' in rec and 'at1' not in rec and self.clock - rec['loose'] >= 1.0:
            rec['at1'] = look(self)[0]
        if 'loose' in rec:
            nearest = min(self.side(FS.DEFENSE), key=lambda d: math.hypot(d.x - c.x, d.y - c.y))
            rec['last'] = (c.x, c.y, c.vxs, c.vys, nearest.x, nearest.y)
        return r

    FS.FieldState.step = step
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        rec.clear()
        off, dfn = RR.carry(rng)
        gap, concept = (off['call'][0], off['call'][1]) if off.get('call') else (FS.GAP_ORDER[i % 6], 'inside')
        r = I.resolveRun(off, dfn, gap=gap, concept=concept, rng=rng, formation=rng.choice(FS.RUN_FORMATIONS),
                         yardsToEndzone=75.0)
        row = {'yds': r['yards'], 'room': 75.0, 'oob': bool(r.get('outOfBounds')), 'at': rec.get('at'), 'at1': rec.get('at1')}
        if rec.get('last') and not r.get('touchdown') and not r.get('outOfBounds'):
            cx, cy, cvx, cvy, tx, ty = rec['last']
            row['end'] = _side(cx, cy, cvx, cvy, tx, ty)
        rows.append(row)
    FS.FieldState.step = orig
    report('sim', rows)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 3000, int(a[2]) if len(a) > 2 else 7)
    else:
        nfl(int(a[1]) if len(a) > 1 else 999)
