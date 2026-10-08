"""How a back gets downhill on an inside run -- NFL (Big Data Bowl 2019, 2017 weeks 1-6, licensed, local reference only)
against the sim, measured the same way.

Every half second from the handoff, while the run is live: the runner's depth past the line, how far he has moved
across the field since the handoff, and the share of his speed going downfield (his velocity along the offense's
direction over his speed). Inside runs: NFL by the play-by-play gap (tackle / guard / middle), the sim's non-sweeps.
Usage: python tools/nfl_reference/bdb2019_downhill.py nfl [games] | sim [carries] [seed]   (run from the repo root)"""
import collections, glob, math, os, random, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
AFTER = (0.0, 0.5, 1.0, 1.5, 2.0)


def report(name, rows):
    print('== %s inside runs: %d' % (name, len(rows)))
    for t in AFTER:
        g = [r[t] for r in rows if t in r]
        if len(g) < 30:
            continue
        print('  handoff +%.1f s (%4d live) | depth %+5.1f yd | across %4.1f yd | downfield share of his speed %3.0f%% | speed %.1f yd/s' % (
            t, len(g), st.median(x[0] for x in g), st.median(x[1] for x in g),
            100 * st.median(x[2] for x in g), st.median(x[3] for x in g)))


def nfl(nGames=999):
    import bdb2019_end_runs as E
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
            if car not in fr[hand]:
                continue
            y0 = fr[hand][car][1]
            row = {}
            for t in AFTER:
                f = hand + int(round(t * 10))
                if f > end or f not in fr or car not in fr[f] or (f - 1) not in fr or car not in fr[f - 1]:
                    continue
                x, y = fr[f][car][:2]
                vx, vy = (x - fr[f - 1][car][0]) * 10.0, (y - fr[f - 1][car][1]) * 10.0
                sp = math.hypot(vx, vy)
                row[t] = ((x - los) * sx, abs(y - y0), (vx * sx / sp) if sp > 0.5 else 0.0, sp)
            rows.append(row)
    report('NFL', rows)


def sim(n=1500, seed=7):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import realrun_check as RR
    import initiative as I
    import field_state as FS
    rec = {}
    orig = FS.FieldState.step

    def step(self, *a, **k):
        r = orig(self, *a, **k)
        if self.ballCarrier == 'rb':
            c = self.get('rb')
            if 'hand' not in rec:
                rec['hand'], rec['y0'] = self.clock, c.y
            t = self.clock - rec['hand']
            for T in AFTER:
                if T not in rec['row'] and t >= T - 1e-9:
                    sp = math.hypot(c.vxs, c.vys)
                    rec['row'][T] = (c.x - self.los, abs(c.y - rec['y0']), (c.vxs / sp) if sp > 0.5 else 0.0, sp)
        return r

    FS.FieldState.step = step
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        rec.clear()
        rec['row'] = {}
        off, dfn = RR.carry(rng)
        gap, concept = (off['call'][0], off['call'][1]) if off.get('call') else (FS.GAP_ORDER[i % 6], 'inside')
        I.resolveRun(off, dfn, gap=gap, concept=concept, rng=rng, formation=rng.choice(FS.RUN_FORMATIONS))
        if concept != 'sweep':
            rows.append(dict(rec['row']))
    FS.FieldState.step = orig
    report('sim', rows)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 1500, int(a[2]) if len(a) > 2 else 7)
    else:
        nfl(int(a[1]) if len(a) > 1 else 999)
