"""How fast a loose ball carrier runs against the men chasing him -- NFL designed runs (Big Data Bowl 2019, 2017 weeks 1-6,
licensed, local reference only) against the sim (owner, 2026-11-03, breakaway pursuit: the sim's back runs at his top
speed in the open and nobody behind him closes). Each man's TOP is his fastest tracked speed in the six weeks (`s`).
On runs that reach `MARK` yards past the line: at `MARK`, the carrier's speed and its share of his top, and the nearest
defender behind or level with him -- his speed, its share of his top, and the gap.
Usage: python tools/nfl_reference/bdb2019_open_field_speed.py nfl | sim [carries] [seed]   (run from the repo root)"""
import collections, csv, glob, math, os, random, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
MARKS = (15.0, 25.0, 35.0)


def report(name, rows):
    for m in MARKS:
        g = [r[m] for r in rows if r.get(m)]
        if len(g) < 5:
            continue
        print('%s at %2.0f yd (%3d runs): carrier %.1f yd/s = %.0f%% of his top | nearest chaser %.1f yd back at %.1f yd/s = %.0f%% of his top | chaser top - carrier top %+.1f yd/s (p50)' % (
            name, m, len(g), st.median(x[0] for x in g), 100 * st.median(x[1] for x in g), st.median(x[2] for x in g),
            st.median(x[3] for x in g), 100 * st.median(x[4] for x in g), st.median(x[5] for x in g)))


def nfl():
    import bdb2019_end_runs as E
    ps = E.plays()
    top = collections.defaultdict(float)
    paths = sorted(glob.glob(os.path.join(E.D, 'tracking_gameId_*.csv')))
    for path in paths:
        with open(path) as fh:
            for r in csv.DictReader(fh):
                if r['team'] != 'ball' and r['s'] not in ('NA', ''):
                    s = float(r['s'])
                    if s < 12.5 and s > top[r['nflId']]:
                        top[r['nflId']] = s
    rows = []
    for path in paths:
        sp = {}
        gid = os.path.basename(path)[16:26]
        with open(path) as fh:
            for r in csv.DictReader(fh):
                if r['team'] != 'ball' and r['s'] not in ('NA', ''):
                    sp[(r['playId'], int(r['frame.id']), r['nflId'])] = float(r['s'])
        for k, fr in E.track(path, {k for k in ps if k[0] == gid}).items():
            p = ps[k]
            if p['yards'] < min(MARKS):
                continue
            ids = sorted(fr)
            ev = {}
            for f in ids:
                for v in fr[f].values():
                    if v[3] not in ('NA', ''):
                        ev.setdefault(v[3], f)
            snap, hand = ev.get('ball_snap'), ev.get('handoff')
            if snap is None or hand is None or 'ball' not in fr[snap]:
                continue
            side = p['side']
            los = fr[snap]['ball'][0]
            sx = 1.0 if st.mean(v[0] for kk, v in fr[snap].items() if kk != 'ball' and v[2] == side) < los else -1.0
            f2 = min(ids, key=lambda f: abs(f - (hand + 3)))
            b2 = fr[f2].get('ball')
            if b2 is None:
                continue
            car = min((x for x, v in fr[f2].items() if x != 'ball' and v[2] == side),
                      key=lambda x: math.hypot(fr[f2][x][0] - b2[0], fr[f2][x][1] - b2[1]))
            row = {}
            for f in ids:
                if f < hand or car not in fr[f]:
                    continue
                cx, cy = fr[f][car][0], fr[f][car][1]
                for m in MARKS:
                    if m not in row and (cx - los) * sx >= m:
                        behind = [(math.hypot(v[0] - cx, v[1] - cy), x) for x, v in fr[f].items()
                                  if x != 'ball' and v[2] != side and (v[0] - cx) * sx <= 0.5]
                        cs = sp.get((k[1], f, car))
                        if not behind or cs is None or not top.get(car):
                            continue
                        d, x = min(behind)
                        ds = sp.get((k[1], f, x))
                        if ds is None or not top.get(x):
                            continue
                        row[m] = (cs, cs / top[car], d, ds, ds / top[x], top[x] - top[car])
            if row:
                rows.append(row)
    report('NFL', rows)


def sim(n=4000, seed=7):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import realrun_check as RR, initiative as I, field_state as FS
    orig = FS.FieldState.step
    rec = {}

    def step(self, *a, **k):
        r = orig(self, *a, **k)
        c = self.get(self.ballCarrier) if self.ballCarrier else None
        if c is None or c.side != FS.OFFENSE:
            return r
        for m in MARKS:
            if m not in rec and c.x - self.los >= m:
                behind = [(math.hypot(d.x - c.x, d.y - c.y), d) for d in self.side(FS.DEFENSE) if d.x - c.x <= 0.5]
                if behind:
                    dist, d = min(behind, key=lambda t: t[0])
                    cs, ds = math.hypot(c.vxs, c.vys), math.hypot(d.vxs, d.vys)
                    rec[m] = (cs, cs / c.topSpeed, dist, ds, ds / d.topSpeed, d.topSpeed - c.topSpeed)
        return r
    FS.FieldState.step = step
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        rec.clear()
        off, dfn = RR.carry(rng)
        gap, concept = (off['call'][0], off['call'][1]) if off.get('call') else (FS.GAP_ORDER[i % 6], 'inside')
        I.resolveRun(off, dfn, gap=gap, concept=concept, rng=rng, formation=rng.choice(FS.RUN_FORMATIONS), yardsToEndzone=75.0)
        if rec:
            rows.append(dict(rec))
    FS.FieldState.step = orig
    report('sim', rows)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 4000, int(a[2]) if len(a) > 2 else 7)
    else:
        nfl()
