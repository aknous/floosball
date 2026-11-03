"""Where the corners are on a run -- NFL designed runs (Big Data Bowl 2019, 2017 weeks 1-6, licensed, local reference
only) against the sim (owner, 2026-11-03, breakaways: the sim's corners are level with a loose carrier, the NFL's in
front of him). Each corner's depth off the line at the snap and 1 / 2 / 3 s after the handoff, and how far he is from
the ball across; and his depth against the carrier's at the same moments (+ = deeper than the ball).
Usage: python tools/nfl_reference/bdb2019_corner_run_depth.py nfl | sim [carries] [seed]   (run from the repo root)"""
import csv, glob, math, os, random, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
TIMES = (0.0, 1.0, 2.0, 3.0)


def report(name, rows):
    print('== %s: %d corner-runs' % (name, len(rows)))
    for t in TIMES:
        g = [r[t] for r in rows if t in r]
        if g:
            print('  %.0f s after the handoff: %.1f yd off the line, %.1f yd deeper than the ball, %.1f across (p50) | shallower than the ball %d%%' % (
                t, st.median(x[0] for x in g), st.median(x[1] for x in g), st.median(x[2] for x in g),
                100 * sum(1 for x in g if x[1] < 0) // len(g)))


def nfl():
    import bdb2019_end_runs as E
    pos = {r['nflId']: r['PositionAbbr'] for r in csv.DictReader(open(os.path.join(E.D, 'players.csv')))}
    ps = E.plays()
    rows = []
    for path in sorted(glob.glob(os.path.join(E.D, 'tracking_gameId_*.csv'))):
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
            side = p['side']
            los = fr[snap]['ball'][0]
            sx = 1.0 if st.mean(v[0] for kk, v in fr[snap].items() if kk != 'ball' and v[2] == side) < los else -1.0
            f2 = min(ids, key=lambda f: abs(f - (hand + 3)))
            b2 = fr[f2].get('ball')
            if b2 is None:
                continue
            car = min((x for x, v in fr[f2].items() if x != 'ball' and v[2] == side),
                      key=lambda x: math.hypot(fr[f2][x][0] - b2[0], fr[f2][x][1] - b2[1]))
            end = min((ev[e] for e in ('tackle', 'out_of_bounds', 'touchdown') if e in ev), default=ids[-1])
            for x in fr[snap]:
                if x == 'ball' or fr[snap][x][2] == side or pos.get(x) != 'CB':
                    continue
                row = {}
                for t in TIMES:
                    f = hand + int(round(t * 10))
                    if f > end or x not in fr.get(f, {}) or car not in fr.get(f, {}):
                        continue
                    v, c = fr[f][x], fr[f][car]
                    row[t] = ((v[0] - los) * sx, (v[0] - c[0]) * sx, abs(v[1] - c[1]))
                rows.append(row)
    report('NFL', rows)


def sim(n=3000, seed=7):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import realrun_check as RR, initiative as I, field_state as FS
    orig = FS.FieldState.step
    rec = {}

    def step(self, *a, **k):
        r = orig(self, *a, **k)
        c = self.get(self.ballCarrier) if self.ballCarrier else None
        if c is None or c.side != FS.OFFENSE or self.ballCarrier == 'qb':
            return r
        if 'hand' not in rec:
            rec['hand'] = self.clock
        dt = self.clock - rec['hand']
        for t in TIMES:
            if t not in rec and dt >= t - 1e-9:
                rec[t] = {s: (self.get(s).x - self.los, self.get(s).x - c.x, abs(self.get(s).y - c.y)) for s in ('cb1', 'cb2')}
        return r
    FS.FieldState.step = step
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        rec.clear()
        off, dfn = RR.carry(rng)
        gap, concept = (off['call'][0], off['call'][1]) if off.get('call') else (FS.GAP_ORDER[i % 6], 'inside')
        I.resolveRun(off, dfn, gap=gap, concept=concept, rng=rng, formation=rng.choice(FS.RUN_FORMATIONS), yardsToEndzone=75.0)
        for s in ('cb1', 'cb2'):
            rows.append({t: rec[t][s] for t in TIMES if t in rec})
    FS.FieldState.step = orig
    report('sim', rows)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 3000, int(a[2]) if len(a) > 2 else 7)
    else:
        nfl()
