"""The fight inside on a run: each interior blocker and the defender in front of him -- NFL (Big Data Bowl 2019, 2017 weeks
1-6, every player tracked, licensed, local reference only) against the sim, measured the same way.

Designed runs by a back, no penalty. The interior blockers are the three offensive men nearest the ball at the snap (the
centre and guards); each one's man is the nearest defender in front of him within `PAIR_YARDS` at the snap. With the
offense attacking +x and depth measured past the line of scrimmage:
  * each man's speed 0.2 / 0.4 / 0.6 s after the snap -- the get-off;
  * when they meet (centres within `MEET` yards), and where: the pair's midpoint past the line;
  * how that midpoint moves from the meeting to 0.5 and 1.0 s after it -- who is driving whom (+ = toward the defense);
  * the defender's depth 1.0 s after the snap, and how often he is more than a yard into the backfield.
  * how long the block lasts: still together (centres within `SPLIT`) 0.5 / 1.0 / 1.5 s after they met, and the defender
    still blocked by anybody (an offensive man other than the passer and carrier within `HELD`) -- a combo or a zone
    hand-off keeps him blocked though his first man has gone;
Split all runs / short yardage (3rd or 4th and 1-2, or goal to go inside the 3).
Usage: python -I tools/nfl_reference/bdb2019_interior_pairs.py nfl [games] | sim [carries] [seed]   (run from the repo root)"""
import collections, csv, glob, math, os, random, statistics as st, sys

sys.path.insert(0, os.path.join(os.getcwd(), 'tools', 'nfl_reference'))
PAIR_YARDS = 3.0
MEET = 1.0
SPLIT = 1.5                      # the block is over when their centres are this far apart
HELD = 1.2                       # a defender with an offensive man this close is still blocked, by whoever
AT = (0.2, 0.4, 0.6)


def summarize(label, pairs):
    if not pairs:
        print(label, 'none')
        return
    m = lambda v: st.median(v) if v else float('nan')
    print('%s: %d pairs' % (label, len(pairs)))
    for i, t in enumerate(AT):
        print('   +%.1f s  blocker %.1f yd/s, defender %.1f yd/s' % (t, m([p['ob'][i] for p in pairs if p['ob'][i] is not None]),
                                                                  m([p['de'][i] for p in pairs if p['de'][i] is not None])))
    met = [p for p in pairs if p['meet'] is not None]
    print('   met %d%%, at p50 %.2f s, the pair %+.2f yd past the line (blocker had come %.2f yd, defender %.2f)' % (
        100 * len(met) // len(pairs), m([p['meet'][0] for p in met]), m([p['meet'][1] for p in met]),
        m([p['meet'][2] for p in met]), m([p['meet'][3] for p in met])))
    for k, lab in (('d05', '0.5'), ('d10', '1.0')):
        v = [p[k] for p in met if p.get(k) is not None]
        if v:
            print('   the pair moved %+.2f yd in the %s s after (p25 %+.2f, p75 %+.2f; + = into the defense)' % (
                m(v), lab, sorted(v)[len(v) // 4], sorted(v)[3 * len(v) // 4]))
    for h in (0.5, 1.0, 1.5):
        v = [p for p in met if p.get('last', 0.0) >= h]
        if v:
            print('   still together %.1f s after they met: %d%% (of %d followed that long)' % (
                h, 100 * sum(1 for p in v if p.get('dur') is None or p['dur'] > h) // len(v), len(v)))
    for h in (0.5, 1.0, 1.5):
        v = [p['held'][h] for p in met if p.get('held') and p['held'].get(h) is not None]
        if v:
            print('   the defender still blocked by somebody %.1f s after: %d%%' % (h, 100 * sum(v) // len(v)))
    dd = [p['dDepth'] for p in pairs if p.get('dDepth') is not None]
    print('   defender at 1.0 s: depth p50 %+.2f, more than a yard into the backfield %d%%' % (
        m(dd), 100 * sum(x < -1.0 for x in dd) // max(1, len(dd))))


def pairOf(los, sx, offense, defense):
    """[(blocker key, defender key)] for the three offensive men nearest the ball."""
    inner = sorted(offense, key=lambda kv: abs(kv[1][1] - offense[0][1][1]) if False else 0)
    return inner


def track(series, los, sx, bKey, dKey, snapT, offense=()):
    """One pair's numbers from `series[t] -> {key: (x, y)}`, t in seconds since the snap."""
    ts = sorted(series)
    d = lambda v: (v[0] - los) * sx
    def at(t):
        best = min(ts, key=lambda u: abs(u - t))
        return series[best] if abs(best - t) < 0.06 else None
    def speed(k, t):
        a, b = at(t), at(t - 0.1)
        if a is None or b is None or k not in a or k not in b:
            return None
        return math.hypot(a[k][0] - b[k][0], a[k][1] - b[k][1]) / 0.1
    p = {'ob': [speed(bKey, t) for t in AT], 'de': [speed(dKey, t) for t in AT], 'meet': None}
    s0 = series[ts[0]]
    for t in ts:
        f = series[t]
        if bKey in f and dKey in f and math.hypot(f[bKey][0] - f[dKey][0], f[bKey][1] - f[dKey][1]) <= MEET:
            mid = (d(f[bKey]) + d(f[dKey])) / 2.0
            p['meet'] = (t, mid, d(f[bKey]) - d(s0[bKey]), d(s0[dKey]) - d(f[dKey]))
            for k, dt in (('d05', 0.5), ('d10', 1.0)):
                g = at(t + dt)
                if g is not None and bKey in g and dKey in g:
                    p[k] = (d(g[bKey]) + d(g[dKey])) / 2.0 - mid
            p['last'] = max(ts) - t
            p['held'] = {h: (lambda g: None if g is None or dKey not in g else any(
                k in g and math.hypot(g[k][0] - g[dKey][0], g[k][1] - g[dKey][1]) <= HELD for k in offense))(at(t + h))
                for h in (0.5, 1.0, 1.5)}
            p['dur'] = next((u - t for u in ts if u > t and bKey in series[u] and dKey in series[u]
                             and math.hypot(series[u][bKey][0] - series[u][dKey][0],
                                            series[u][bKey][1] - series[u][dKey][1]) > SPLIT), None)
            break
    g = at(1.0)
    if g is not None and dKey in g:
        p['dDepth'] = d(g[dKey])
    return p


def nfl(nGames=999):
    import bdb2019_end_runs as E
    position = {r['nflId']: r['PositionAbbr'] for r in csv.DictReader(open(os.path.join(E.D, 'players.csv')))}
    games = {r['gameId']: r for r in csv.DictReader(open(os.path.join(E.D, 'games.csv')))}
    want = {}
    for r in csv.DictReader(open(os.path.join(E.D, 'plays.csv'))):
        if r['PassResult'] not in ('', 'NA') or r['isSTPlay'] == 'TRUE' or r['isPenalty'] == 'TRUE':
            continue
        d = r['playDescription']
        if 'scrambles' in d or 'kneels' in d or 'sneak' in d.lower():
            continue
        g = games.get(r['gameId'])
        if g is None:
            continue
        side = 'home' if r['possessionTeam'] == g['homeTeamAbbr'] else 'away'
        yl = int(r['yardlineNumber']) if r['yardlineNumber'] not in ('', 'NA') else 50
        toEnd = yl if r['yardlineSide'] != r['possessionTeam'] else 100 - yl
        short = (r['down'] in ('3', '4') and int(r['yardsToGo']) <= 2) or toEnd <= 3
        want[(r['gameId'], r['playId'])] = (side, short)
    out = {'all': [], 'short': []}
    for path in sorted(glob.glob(os.path.join(E.D, 'tracking_gameId_*.csv')))[:nGames]:
        gid = os.path.basename(path)[16:26]
        mine = {k for k in want if k[0] == gid}
        if not mine:
            continue
        for k, fr in E.track(path, mine).items():
            side, short = want[k]
            frames = sorted(fr)
            snap = next((f for f in frames for v in fr[f].values() if v[3] == 'ball_snap'), None)
            if snap is None or 'ball' not in fr[snap]:
                continue
            los, by = fr[snap]['ball'][0], fr[snap]['ball'][1]
            offs = [(n, v) for n, v in fr[snap].items() if n != 'ball' and v[2] == side]
            defs = [(n, v) for n, v in fr[snap].items() if n != 'ball' and v[2] != side]
            if not offs or not defs:
                continue
            sx = 1.0 if st.mean(v[0] for _, v in offs) < los else -1.0
            line = sorted((n for n, v in offs if abs((v[0] - los) * sx) <= 2.0), key=lambda n: abs(fr[snap][n][1] - by))[:3]
            series = {(f - snap) / 10.0: {n: (v[0], v[1]) for n, v in fr[f].items() if n != 'ball'}
                      for f in frames if snap <= f <= snap + 35}
            taken = set()
            for b in line:
                bx, byy = fr[snap][b][0], fr[snap][b][1]
                cand = [(math.hypot(v[0] - bx, v[1] - byy), n) for n, v in defs
                        if (v[0] - los) * sx > 0 and n not in taken and math.hypot(v[0] - bx, v[1] - byy) <= PAIR_YARDS]
                if not cand:
                    continue
                dn = min(cand)[1]
                taken.add(dn)
                p = track(series, los, sx, b, dn, 0.0, offense=[n for n, v in offs if position.get(n) not in ('QB', 'RB')])
                out['all'].append(p)
                if short:
                    out['short'].append(p)
    summarize('NFL interior pairs, all runs', out['all'])
    summarize('NFL interior pairs, short yardage and goal line', out['short'])


def sim(n=600, seed=21):
    sys.path.insert(0, os.getcwd())
    import logging
    logging.disable(logging.CRITICAL)
    import field_state as FS
    import initiative as I
    import realrun_check as RN
    import realroster_check as RR
    rng = random.Random(seed)
    out = {'all': [], 'short': []}
    for i in range(n):
        off, dfn = RN.carry(rng)
        gap, concept = (off['call'][0], off['call'][1]) if off.get('call') else ('B-right', 'inside')
        if concept == 'sneak':
            continue
        short = i % 3 == 0
        d = dict(dfn)
        if short:
            off = dict(off)
            off['situation'] = dict(off.get('situation') or {}, ytg=1, down=3, toEndzone=50.0)
            d['front'] = RR.schemeFront('shortYardage', '43')
        series, meta = {}, {}

        def obs(field, phase, _s=series, _m=meta):
            if not _s:
                _m['los'] = field.los
                inner = sorted((a for a in field.side(FS.OFFENSE) if a.slot in FS.OFFENSE_LINE), key=lambda a: abs(a.y))[:3]
                taken = set()
                pairs = []
                for b in inner:
                    cand = [(math.hypot(dd.x - b.x, dd.y - b.y), dd.slot) for dd in field.side(FS.DEFENSE)
                            if dd.x > field.los and dd.slot not in taken and math.hypot(dd.x - b.x, dd.y - b.y) <= PAIR_YARDS]
                    if cand:
                        s_ = min(cand)[1]
                        taken.add(s_)
                        pairs.append((b.slot, s_))
                _m['pairs'] = pairs
                _m['offense'] = [a.slot for a in field.side(FS.OFFENSE) if a.slot not in ('qb', 'rb')]
            t = round(field.clock, 2)
            if t <= 3.5 and t not in _s:
                _s[t] = {a.slot: (a.x, a.y) for a in field.actors.values()}
        I.resolveRun(off, d, gap=gap, concept=concept, rng=rng, formation=rng.choice(FS.RUN_FORMATIONS), observer=obs)
        if not series:
            continue
        t0 = min(series)
        shifted = {round(t - t0, 2): v for t, v in series.items()}
        for b, dn in meta.get('pairs', []):
            p = track(shifted, meta['los'], 1.0, b, dn, 0.0, offense=meta.get('offense', ()))
            out['short' if short else 'all'].append(p)
    summarize('sim interior pairs, all runs', out['all'])
    summarize('sim interior pairs, short yardage (3rd and 1, short-yardage front)', out['short'])


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 600, int(a[2]) if len(a) > 2 else 21)
    else:
        nfl(int(a[1]) if len(a) > 1 else 999)
