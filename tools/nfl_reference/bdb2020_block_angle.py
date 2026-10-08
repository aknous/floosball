"""Where a blocker is on the man he is blocking -- NFL run plays (Big Data Bowl 2020: one frame per play, at the handoff;
licensed, local reference only) -- against the sim, the same way.

For every defender with an offensive player (not the ball carrier) within `PAIR` yards: the angle between the way the
defender's body faces (`Orientation`) and the direction to that offensive player. 0 = straight in front of him, 90 = at
his side, 180 = at his back. ⚠️ 2017 ORIENTATION IS KNOWN TO BE ROTATED 90 DEGREES in this dataset; the check is that a
down lineman faces the offense, and the season with the offset is corrected (or both are shown) before anything is read.
Usage: python tools/nfl_reference/bdb2020_block_angle.py nfl | sim [carries] [seed]   (run from the repo root)"""
import collections, csv, math, os, random, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2020/train.csv'
PAIR = 1.2
DL = ('DE', 'DT', 'NT', 'DL')
LB = ('OLB', 'ILB', 'MLB', 'LB')
BUCKETS = (45, 90, 135, 180)


def report(name, rows):
    for group in ('DL', 'LB', 'DB'):
        g = [a for grp, a in rows if grp == group]
        if not g:
            continue
        n = len(g)
        cuts = [0] + list(BUCKETS)
        shares = ['%d-%d %4.1f%%' % (lo, hi, 100 * sum(1 for a in g if lo <= a < hi or (hi == 180 and a == 180)) / n)
                  for lo, hi in zip(cuts, cuts[1:])]
        print('  %-4s %-5s n %5d | %s' % (name, group, n, ' | '.join(shares)))


def unit(deg):
    r = math.radians(deg)
    return math.sin(r), math.cos(r)


def nfl():
    plays = collections.defaultdict(list)
    for r in csv.DictReader(open(D)):
        plays[(r['GameId'], r['PlayId'])].append(r)
    for season in ('2017', '2018'):
        for fix in ((0.0, 90.0) if season == '2017' else (0.0,)):
            rows, facing = [], []
            for k, ps in plays.items():
                if ps[0]['Season'] != season:
                    continue
                poss = ps[0]['PossessionTeam']
                home = ps[0]['HomeTeamAbbr']
                offTeam = 'home' if poss == home else 'away'
                # play direction: offense attacks +x when 'right'
                sx = 1.0 if ps[0]['PlayDirection'] == 'right' else -1.0
                rusher = ps[0]['NflIdRusher']
                off = [p for p in ps if p['Team'] == offTeam and p['NflId'] != rusher]
                dfn = [p for p in ps if p['Team'] != offTeam]
                for d in dfn:
                    if d['Orientation'] in ('', 'NA'):
                        continue
                    o = (float(d['Orientation']) + fix) % 360.0
                    fx, fy = unit(o)
                    pos = d['Position']
                    grp = 'DL' if pos in DL else 'LB' if pos in LB else 'DB'
                    if grp == 'DL':
                        facing.append(fx * -sx)          # toward the offense's backfield = -sx along x
                    dx0, dy0 = float(d['X']), float(d['Y'])
                    near = min(off, key=lambda p: math.hypot(float(p['X']) - dx0, float(p['Y']) - dy0))
                    bx, by = float(near['X']) - dx0, float(near['Y']) - dy0
                    dist = math.hypot(bx, by)
                    if dist > PAIR or dist < 1e-6:
                        continue
                    c = max(-1.0, min(1.0, (bx * fx + by * fy) / dist))
                    rows.append((grp, math.degrees(math.acos(c))))
            fs = sorted(facing)
            print('== NFL %s orientation +%d: down linemen facing the offense (cos to its backfield) p50 %.2f' % (
                season, fix, fs[len(fs) // 2] if fs else float('nan')))
            report('NFL', rows)


def sim(n=300, seed=7):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import realrun_check as RR, initiative as I, field_state as FS
    rows = []
    orig = FS.FieldState.step

    def step(self, *a, **k):
        r = orig(self, *a, **k)
        if self.ballCarrier == 'rb' and not getattr(self, '_angled', False):
            self._angled = True                   # the handoff: once a play, as the NFL frame is
            for d in self.side(FS.DEFENSE):
                near = min((m for m in self.side(FS.OFFENSE) if m.slot != 'rb'),
                           key=lambda m: math.hypot(m.x - d.x, m.y - d.y))
                bx, by = near.x - d.x, near.y - d.y
                dist = math.hypot(bx, by)
                if dist > PAIR or dist < 1e-6:
                    continue
                c = max(-1.0, min(1.0, (bx * d.fx + by * d.fy) / dist))
                grp = 'DL' if d.slot in FS.DEFENSE_LINE and d.onTheLine else 'LB' if d.slot in ('lb', 'de', 'dl5') else 'DB'
                rows.append((grp, math.degrees(math.acos(c))))
        return r

    FS.FieldState.step = step
    for i in range(n):
        rng = random.Random(seed * 1000003 + i)
        off, dfn = RR.carry(rng)
        gap, concept = (off['call'][0], off['call'][1]) if off.get('call') else (FS.GAP_ORDER[i % 6], 'inside')
        I.resolveRun(off, dfn, gap=gap, concept=concept, rng=rng, formation=rng.choice(FS.RUN_FORMATIONS))
    FS.FieldState.step = orig
    print('== sim, at the handoff')
    report('sim', rows)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 300, int(a[2]) if len(a) > 2 else 7)
    else:
        nfl()
