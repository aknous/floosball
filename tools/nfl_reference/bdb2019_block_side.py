"""Does the back read the block -- NFL inside runs (Big Data Bowl 2019, 2017 weeks 1-6, licensed, local reference only)
against the sim, measured the same way.

When the runner reaches the line (depth 0, or his deepest point if he never does), the nearest ENGAGED PAIR -- a
defender within `PAIR` yards of an offensive lineman or tight end, both within `NEAR` yards of the runner -- and which side
of the blocker the runner is on: the DEFENDER'S side (across the field, the same side of the blocker the defender is on:
running into the man's reach) or the SEALED side (the blocker between them). Shares, and stuff rate and median yards for
each; plus how far across from the blocker he passes, and how often that pair's defender gets within a yard of him in the
next second. ⚠️ On the sim side that last figure only counts runs that REACH the line, so its 'stuffed when he does' is
not comparable with the NFL's.
Usage: python tools/nfl_reference/bdb2019_block_side.py nfl [games] | sim [carries] [seed]   (run from the repo root)"""
import collections, csv, glob, math, os, random, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
PAIR = 1.2
NEAR = 3.0
OL = ('C', 'G', 'T', 'OG', 'OT', 'TE')


def report(name, rows):
    n = len(rows)
    has = [r for r in rows if r['side'] is not None]
    print('== %s inside runs: %d | stuffed %.1f%% | an engaged pair within %.0f yd at the line: %d%%' % (
        name, n, 100 * sum(1 for r in rows if r['yds'] <= 0) / n, NEAR, 100 * len(has) // max(1, n)))
    for side in ('defender', 'sealed'):
        g = [r for r in has if r['side'] == side]
        if g:
            print('  on the %-8s side of the block: %4.1f%% of runs | stuffed %5.1f%% | median %4.1f yd | passes %.1f yd across from the blocker (p50)' % (
                side, 100 * len(g) / n, 100 * sum(1 for r in g if r['yds'] <= 0) / len(g), st.median(r['yds'] for r in g),
                st.median(r['across'] for r in g)))
            hit = [r for r in g if r.get('touch')]
            print('      the pair defender gets within 1 yd of him in the next second: %d%% | when he does, stuffed %d%%, median %.1f' % (
                100 * len(hit) // len(g), 100 * sum(1 for r in hit if r['yds'] <= 0) // max(1, len(hit)),
                st.median(r['yds'] for r in hit) if hit else 0.0))
    g = [r for r in rows if r['side'] is None]
    if g:
        print('  no engaged pair near him at the line: %4.1f%% of runs | stuffed %5.1f%% | median %4.1f yd' % (
            100 * len(g) / n, 100 * sum(1 for r in g if r['yds'] <= 0) / len(g), st.median(r['yds'] for r in g)))


def classify(rx, ry, blockers, defenders):
    """blockers/defenders: lists of (x, y). The nearest engaged pair near the runner and his side of it."""
    best = None
    for bx, by in blockers:
        if math.hypot(bx - rx, by - ry) > NEAR:
            continue
        for dx, dy in defenders:
            if math.hypot(dx - bx, dy - by) > PAIR or math.hypot(dx - rx, dy - ry) > NEAR:
                continue
            d = math.hypot(bx - rx, by - ry) + math.hypot(dx - rx, dy - ry)
            if best is None or d < best[0]:
                best = (d, bx, by, dx, dy)
    if best is None:
        return None, None, None
    _d, bx, by, dx, dy = best
    s = 1.0 if dy >= by else -1.0
    return ('defender' if (ry - by) * s > 0.0 else 'sealed'), abs(ry - by), (dx, dy)


def nfl(nGames=999):
    import bdb2019_end_runs as E
    pos = {r['nflId']: r['PositionAbbr'] for r in csv.DictReader(open(os.path.join(E.D, 'players.csv')))}
    ps = {k: v for k, v in E.plays().items() if v['gap'] != 'end'}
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
            sx = 1.0 if st.mean(v[0] for v in off) < fr[snap]['ball'][0] else -1.0
            los = fr[snap]['ball'][0]
            f2 = min(ids, key=lambda f: abs(f - (hand + 3)))
            b2 = fr[f2].get('ball')
            if b2 is None:
                continue
            car = min((x for x, v in fr[f2].items() if x != 'ball' and v[2] == side),
                      key=lambda x: math.hypot(fr[f2][x][0] - b2[0], fr[f2][x][1] - b2[1]))
            at = None
            deepest = None
            for f in ids:
                if f < hand or f > end or car not in fr[f]:
                    continue
                dep = (fr[f][car][0] - los) * sx
                if dep >= 0.0:
                    at = f
                    break
                if deepest is None or dep > deepest[0]:
                    deepest = (dep, f)
            if at is None:
                at = deepest[1] if deepest else None
            if at is None:
                continue
            rx, ry = fr[at][car][:2]
            blk = [v[:2] for x, v in fr[at].items() if x not in ('ball', car) and v[2] == side and pos.get(x) in OL]
            dids = [x for x, v in fr[at].items() if x != 'ball' and v[2] != side]
            dfn = [fr[at][x][:2] for x in dids]
            s, across, dpos = classify(rx, ry, blk, dfn)
            touch = False
            if dpos is not None:
                did = dids[dfn.index(dpos)]
                for f in range(at, min(end, at + 10) + 1):
                    if f in fr and did in fr[f] and car in fr[f] and math.hypot(
                            fr[f][did][0] - fr[f][car][0], fr[f][did][1] - fr[f][car][1]) <= 1.0:
                        touch = True
                        break
            rows.append({'side': s, 'across': across, 'yds': p['yards'], 'touch': touch})
    report('NFL', rows)


def sim(n=1500, seed=7):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import realrun_check as RR
    import initiative as I
    import field_state as FS
    rec = {}
    orig = FS.FieldState.step
    OLS = set(FS.OFFENSE_LINE) | {'te', 'hb'}

    def step(self, *a, **k):
        r = orig(self, *a, **k)
        if self.ballCarrier == 'rb' and 'at' in rec and 'pairSlot' in rec and not rec.get('touch'):
            c = self.get('rb')
            d = self.get(rec['pairSlot'])
            if d is not None and self.clock - rec['atClock'] <= 1.0 + 1e-9 and math.hypot(d.x - c.x, d.y - c.y) <= 1.0:
                rec['touch'] = True
        if self.ballCarrier == 'rb' and 'at' not in rec:
            c = self.get('rb')
            ds = list(self.side(FS.DEFENSE))
            snapNow = (c.x, c.y, [(m.x, m.y) for m in self.side(FS.OFFENSE) if m.slot in OLS],
                       [(d.x, d.y) for d in ds], [d.slot for d in ds], self.clock)
            dep = c.x - self.los
            if dep >= 0.0:
                rec['at'] = snapNow
                _s, _a, dpos = classify(c.x, c.y, snapNow[2], snapNow[3])
                if dpos is not None:
                    rec['pairSlot'] = snapNow[4][snapNow[3].index(dpos)]
                    rec['atClock'] = self.clock
            elif rec.get('deep') is None or dep > rec['deep'][0]:
                rec['deep'] = (dep, snapNow)
        return r

    FS.FieldState.step = step
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        rec.clear()
        off, dfn = RR.carry(rng)
        gap, concept = (off['call'][0], off['call'][1]) if off.get('call') else (FS.GAP_ORDER[i % 6], 'inside')
        res = I.resolveRun(off, dfn, gap=gap, concept=concept, rng=rng, formation=rng.choice(FS.RUN_FORMATIONS))
        if concept == 'sweep':
            continue
        snapAt = rec.get('at') or (rec['deep'][1] if rec.get('deep') else None)
        if snapAt is None:
            continue
        s, across, _dp = classify(snapAt[0], snapAt[1], snapAt[2], snapAt[3])
        rows.append({'side': s, 'across': across, 'yds': res['yards'], 'touch': bool(rec.get('touch'))})
    FS.FieldState.step = orig
    report('sim', rows)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 1500, int(a[2]) if len(a) > 2 else 7)
    else:
        nfl(int(a[1]) if len(a) > 1 else 999)
