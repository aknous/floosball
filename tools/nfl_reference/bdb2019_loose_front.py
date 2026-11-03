"""Who is still in front of a loose ball carrier, and how fast he gets going -- NFL designed runs (Big Data Bowl 2019, 2017
weeks 1-6, licensed, local reference only) against the sim (owner, 2026-11-03, breakaways: *"ok lets look at both"*).

LOOSE is the first moment the carrier is `LOOSE` yards past the line. Then: the defenders downfield of him by group
(line / linebacker / corner / safety), how far in front and how far across, and where those same men were at the snap.
And the carrier's speed 0.5 / 1 / 2 / 3 s after the handoff on runs that went `LONG`+ yards, as yd/s and as a share of
his top (his fastest tracked speed in the six weeks; the sim's rated top speed).
Usage: python tools/nfl_reference/bdb2019_loose_front.py nfl | sim [carries] [seed]   (run from the repo root)"""
import collections, csv, glob, math, os, random, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
LOOSE = 10.0
LONG = float(os.environ.get("LONG_RUN", "15"))
TIMES = (0.0, 0.5, 1.0, 2.0, 3.0)
GROUP = {'DE': 'line', 'DT': 'line', 'NT': 'line', 'ILB': 'lb', 'MLB': 'lb', 'OLB': 'lb', 'LB': 'lb',
         'CB': 'corner', 'SS': 'safety', 'FS': 'safety', 'S': 'safety', 'DB': 'corner'}
SIM_GROUP = {'cb1': 'corner', 'cb2': 'corner', 's': 'safety', 's2': 'safety', 'lb': 'lb', 'de': 'lb', 'dl5': 'lb'}


def report(name, loose, speeds):
    n = len(loose)
    print('== %s: %d loose runs' % (name, n))
    if n:
        c = collections.Counter(g for r in loose for g, _f, _a, _s in r)
        print('  in front of him, a run: ' + ', '.join('%s %.2f' % (g, c[g] / n) for g in ('safety', 'corner', 'lb', 'line')))
        for g in ('safety', 'corner', 'lb'):
            xs = [(f, a, s) for r in loose for gg, f, a, s in r if gg == g]
            if xs:
                print('    %-6s %.1f yd in front, %.1f yd across (p50); at the snap %.1f yd off the line' % (
                    g, st.median(x[0] for x in xs), st.median(x[1] for x in xs), st.median(x[2] for x in xs)))
        # the corners: how many corners on the field were NOT in front of him
    if speeds:
        print('  carrier on runs of %d+ yd (%d): ' % (LONG, len(speeds)) + ' | '.join(
            '%.1f s %.1f yd/s (%.0f%%)' % (t, st.median(s[t][0] for s in speeds if t in s), 100 * st.median(s[t][1] for s in speeds if t in s))
            for t in TIMES if any(t in s for s in speeds)))


def nfl():
    import bdb2019_end_runs as E
    pos = {r['nflId']: r['PositionAbbr'] for r in csv.DictReader(open(os.path.join(E.D, 'players.csv')))}
    ps = E.plays()
    paths = sorted(glob.glob(os.path.join(E.D, 'tracking_gameId_*.csv')))
    top = collections.defaultdict(float)
    for path in paths:
        with open(path) as fh:
            for r in csv.DictReader(fh):
                if r['team'] != 'ball' and r['s'] not in ('NA', ''):
                    s = float(r['s'])
                    if s < 12.5 and s > top[r['nflId']]:
                        top[r['nflId']] = s
    loose, speeds = [], []
    for path in paths:
        sp = {}
        gid = os.path.basename(path)[16:26]
        with open(path) as fh:
            for r in csv.DictReader(fh):
                if r['team'] != 'ball' and r['s'] not in ('NA', ''):
                    sp[(r['playId'], int(r['frame.id']), r['nflId'])] = float(r['s'])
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
            if p['yards'] >= LONG and top.get(car):
                row = {}
                for t in TIMES:
                    f = hand + int(round(t * 10))
                    s = sp.get((k[1], f, car))
                    if s is not None:
                        row[t] = (s, s / top[car])
                speeds.append(row)
            for f in ids:
                if f < hand or car not in fr[f]:
                    continue
                cx, cy = fr[f][car][0], fr[f][car][1]
                if (cx - los) * sx >= LOOSE:
                    front = []
                    for x, v in fr[f].items():
                        if x == 'ball' or v[2] == side or (v[0] - cx) * sx <= 0.0:
                            continue
                        s0 = fr[snap].get(x)
                        front.append((GROUP.get(pos.get(x, ''), 'other'), (v[0] - cx) * sx, abs(v[1] - cy),
                                      ((s0[0] - los) * sx) if s0 else 0.0))
                    loose.append(front)
                    break
    report('NFL', loose, speeds)


def sim(n=4000, seed=7):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import realrun_check as RR, initiative as I, field_state as FS
    orig = FS.FieldState.step
    rec = {}

    def step(self, *a, **k):
        if 'snap' not in rec:
            rec['snap'] = {d.slot: d.x - self.los for d in self.side(FS.DEFENSE)}
        r = orig(self, *a, **k)
        c = self.get(self.ballCarrier) if self.ballCarrier else None
        if c is None or c.side != FS.OFFENSE or self.ballCarrier == 'qb':
            return r
        if 'hand' not in rec:
            rec['hand'] = self.clock
        dt = self.clock - rec['hand']
        for t in TIMES:
            if t not in rec.setdefault('sp', {}) and dt >= t - 1e-9:
                s = math.hypot(c.vxs, c.vys)
                rec['sp'][t] = (s, s / c.topSpeed)
        if 'front' not in rec and c.x - self.los >= LOOSE:
            rec['front'] = [(SIM_GROUP.get(d.slot, 'line'), d.x - c.x, abs(d.y - c.y), rec['snap'].get(d.slot, 0.0))
                            for d in self.side(FS.DEFENSE) if d.x > c.x]
        return r
    FS.FieldState.step = step
    rng = random.Random(seed)
    loose, speeds = [], []
    for i in range(n):
        rec.clear()
        off, dfn = RR.carry(rng)
        gap, concept = (off['call'][0], off['call'][1]) if off.get('call') else (FS.GAP_ORDER[i % 6], 'inside')
        r = I.resolveRun(off, dfn, gap=gap, concept=concept, rng=rng, formation=rng.choice(FS.RUN_FORMATIONS), yardsToEndzone=75.0)
        if 'front' in rec:
            loose.append(rec['front'])
        if r['yards'] >= LONG and rec.get('sp'):
            speeds.append(dict(rec['sp']))
    FS.FieldState.step = orig
    report('sim', loose, speeds)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 4000, int(a[2]) if len(a) > 2 else 7)
    else:
        nfl()
