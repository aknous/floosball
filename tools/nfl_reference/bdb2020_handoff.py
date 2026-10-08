"""The run at the handoff -- NFL (Big Data Bowl 2020: every 2017-19 run frozen at the handoff, licensed, local reference
only) against the sim, measured the same way.

At the handoff: the runner's depth behind the line, his speed, the NEAREST defender to him and how many defenders are
within 2, 3 and 5 yards; then the run's yards. Runs are banded by the nearest defender and each band reports its share
of runs, its stuff rate (yards <= 0) and its median gain -- so a sim with too many stuffs can be told apart between a
FRONT that is on the runner sooner (more runs in the near bands) and a CONTACT that stops him more often from the same
spot (a higher stuff rate in the same band).
Usage: python tools/nfl_reference/bdb2020_handoff.py nfl | sim [carries] [seed]   (run from the repo root)"""
import collections, csv, math, os, random, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2020/train.csv'
BANDS = ((0, 1.5), (1.5, 2.5), (2.5, 3.5), (3.5, 5.0), (5.0, 99))


def report(name, rows):
    n = len(rows)
    print('== %s: %d runs | stuffed %.1f%% | ypc %.2f | median %.1f' % (
        name, n, 100 * sum(1 for r in rows if r['yds'] <= 0) / n, st.mean(r['yds'] for r in rows),
        st.median(r['yds'] for r in rows)))
    print('  at the handoff: runner %.1f yd behind the line (p50), %.1f yd/s; defenders within 2 / 3 / 5 yd p50 %d / %d / %d' % (
        st.median(r['depth'] for r in rows), st.median(r['speed'] for r in rows),
        st.median(r['n2'] for r in rows), st.median(r['n3'] for r in rows), st.median(r['n5'] for r in rows)))
    for lo, hi in BANDS:
        g = [r for r in rows if lo <= r['near'] < hi]
        if not g:
            continue
        print('  nearest defender %3.1f-%-4s yd: %5.1f%% of runs | stuffed %5.1f%% | median %4.1f | ypc %5.2f' % (
            lo, ('%.1f' % hi) if hi < 90 else '+', 100 * len(g) / n, 100 * sum(1 for r in g if r['yds'] <= 0) / len(g),
            st.median(r['yds'] for r in g), st.mean(r['yds'] for r in g)))


def nfl():
    plays = collections.defaultdict(list)
    for r in csv.DictReader(open(D)):
        plays[r['PlayId']].append(r)
    rows = []
    for pid, rs in plays.items():
        p = rs[0]
        left = p['PlayDirection'] == 'left'
        X = lambda r: (120.0 - float(r['X'])) if left else float(r['X'])
        Y = lambda r: (53.3 - float(r['Y'])) if left else float(r['Y'])
        yl = float(p['YardLine'])
        los = (yl + 10.0) if p['FieldPosition'] == p['PossessionTeam'] else (110.0 - yl)
        rusher = next((r for r in rs if r['NflId'] == p['NflIdRusher']), None)
        if rusher is None:
            continue
        home = p['HomeTeamAbbr'] == p['PossessionTeam']
        offTeam = 'home' if home else 'away'
        defs = [r for r in rs if r['Team'] != offTeam]
        rx, ry = X(rusher), Y(rusher)
        ds = sorted(math.hypot(X(d) - rx, Y(d) - ry) for d in defs)
        if not ds:
            continue
        rows.append({'depth': los - rx, 'speed': float(rusher['S']), 'near': ds[0],
                     'n2': sum(1 for x in ds if x < 2), 'n3': sum(1 for x in ds if x < 3), 'n5': sum(1 for x in ds if x < 5),
                     'yds': float(p['Yards'])})
    report('NFL', rows)


def sim(n=3000, seed=7):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import realrun_check as RR
    import initiative as I
    import field_state as FS
    rec = {}
    orig = FS.FieldState.step

    def step(self, *a, **k):
        r = orig(self, *a, **k)
        if 'at' not in rec and self.ballCarrier == 'rb':
            c = self.get('rb')
            ds = sorted(math.hypot(d.x - c.x, d.y - c.y) for d in self.side(FS.DEFENSE))
            rec['at'] = {'depth': self.los - c.x, 'speed': math.hypot(c.vxs, c.vys), 'near': ds[0],
                         'n2': sum(1 for x in ds if x < 2), 'n3': sum(1 for x in ds if x < 3),
                         'n5': sum(1 for x in ds if x < 5)}
        return r

    FS.FieldState.step = step
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        rec.clear()
        off, dfn = RR.carry(rng)
        gap, concept = (off['call'][0], off['call'][1]) if off.get('call') else (FS.GAP_ORDER[i % 6], 'inside')
        r = I.resolveRun(off, dfn, gap=gap, concept=concept, rng=rng, formation=rng.choice(FS.RUN_FORMATIONS))
        if 'at' in rec:
            rows.append(dict(rec['at'], yds=r['yards']))
    FS.FieldState.step = orig
    report('sim', rows)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 3000, int(a[2]) if len(a) > 2 else 7)
    else:
        nfl()
