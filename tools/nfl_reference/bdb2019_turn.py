"""Where an outside run turns up the field, and what is around the back when he does -- NFL end runs (Big Data Bowl
2019, licensed, local reference only) against the sim's sweeps, measured the same way on both sides.

The turn is the first moment after the handoff that he is running more downfield than across (from positions, not from
any intent). At that moment: how wide he is (yards toward his side from where the ball was snapped) and how deep (from
the line), how long after the handoff; the defenders near him -- outside him and in front (the edge), and inside him in
front (the crease) -- and whether each is free (no offensive player within `BLOCKED_YARDS`, read off positions, the same
for both sides); and where his nearest offensive lineman is relative to him.
Usage: python tools/nfl_reference/bdb2019_turn.py nfl [games] [FORMATION] | sim [carries] [seed] [formation]"""
import collections, csv, glob, math, os, random, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
BLOCKED_YARDS = 1.5          # an offensive player this close to a defender reads as blocking him
NEAR_YARDS = 6.0             # how far from the back a defender counts as near
OL_POS = ('C', 'G', 'T', 'OG', 'OT')


def _q(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(p * len(v)))] if v else float('nan')


def atTurn(back, off, dfn, ol):
    """back: (wide, depth); off / dfn / ol: lists of (wide, depth) in the same frame (wide toward his side, depth
    downfield). The edge and crease read at the turn."""
    bw, bd = back
    row = {'wide': bw, 'depth': bd}
    edge = crease = None
    free = blocked = 0
    for w, d in dfn:
        if math.hypot(w - bw, d - bd) > NEAR_YARDS or d < bd - 1.0:
            continue
        isFree = all(math.hypot(w - ow, d - od) > BLOCKED_YARDS for ow, od in off)
        if isFree:
            free += 1
        else:
            blocked += 1
        if isFree and w > bw:
            edge = min(edge, math.hypot(w - bw, d - bd)) if edge is not None else math.hypot(w - bw, d - bd)
        if isFree and w <= bw:
            crease = min(crease, math.hypot(w - bw, d - bd)) if crease is not None else math.hypot(w - bw, d - bd)
    row['edge'] = edge
    row['crease'] = crease
    row['free'] = free
    row['blocked'] = blocked
    if ol:
        n = min(ol, key=lambda p: math.hypot(p[0] - bw, p[1] - bd))
        row['ol'] = (n[0] - bw, n[1] - bd)
    return row


def report(rows, label):
    print('%s: %d end runs that turned up' % (label, len(rows)))
    for k, lbl in (('wide', 'wide at the turn'), ('depth', 'depth from the line'), ('t', 'seconds after the handoff')):
        v = [r[k] for r in rows]
        print('  %-28s p25 %5.1f  p50 %5.1f  p75 %5.1f' % (lbl, _q(v, .25), _q(v, .5), _q(v, .75)))
    n = len(rows)
    e = [r['edge'] for r in rows if r['edge'] is not None]
    c = [r['crease'] for r in rows if r['crease'] is not None]
    print('  a free man outside him and in front within %.0f yds: %3.0f%%  (nearest p50 %.1f)' % (
        NEAR_YARDS, 100.0 * len(e) / n, _q(e, .5)))
    print('  a free man inside him in front within %.0f yds:     %3.0f%%  (nearest p50 %.1f)' % (
        NEAR_YARDS, 100.0 * len(c) / n, _q(c, .5)))
    print('  defenders near him: free p50 %.0f, blocked p50 %.0f' % (_q([r['free'] for r in rows], .5),
                                                                 _q([r['blocked'] for r in rows], .5)))
    o = [r['ol'] for r in rows if 'ol' in r]
    if o:
        print('  nearest lineman from him: across p25 %.1f p50 %.1f p75 %.1f (+ = outside him), '
              'downfield p50 %.1f' % (_q([x[0] for x in o], .25), _q([x[0] for x in o], .5), _q([x[0] for x in o], .75),
                                      _q([x[1] for x in o], .5)))
    y = [r['yards'] for r in rows if r.get('yards') is not None]
    if y:
        print('  yards on these runs: mean %.2f  p50 %.1f' % (st.mean(y), _q(y, .5)))
    print('  by where he turned:')
    for lo, hi in ((-99, 7), (7, 12), (12, 99)):
        b = [r for r in rows if lo <= r['wide'] < hi]
        if len(b) < 10:
            continue
        o = [r['ol'] for r in b if 'ol' in r]
        print('    %-9s %3.0f%%  t %.1fs  free outside-in-front %3.0f%%  free inside-in-front %3.0f%%  blocked near %.0f  '
              'lineman across %+.1f down %+.1f  yards %.1f' % (
                  ('<%d wide' % hi) if lo < -50 else ('%d+ wide' % lo) if hi > 50 else ('%d-%d' % (lo, hi)),
                  100.0 * len(b) / len(rows), st.median(r['t'] for r in b),
                  100.0 * sum(r['edge'] is not None for r in b) / len(b),
                  100.0 * sum(r['crease'] is not None for r in b) / len(b), st.median(r['blocked'] for r in b),
                  st.median(x[0] for x in o) if o else float('nan'), st.median(x[1] for x in o) if o else float('nan'),
                  st.mean(r['yards'] for r in b)))


def nfl(nGames=999, form=None):
    import bdb2019_end_runs as E
    pos = {r['nflId']: r['PositionAbbr'] for r in csv.DictReader(open(os.path.join(E.D, 'players.csv')))}
    ps = {k: v for k, v in E.plays().items() if v['gap'] == 'end' and (form is None or v['form'] == form)}
    rows = []
    for path in sorted(glob.glob(os.path.join(E.D, 'tracking_gameId_*.csv')))[:nGames]:
        gid = os.path.basename(path)[16:26]
        for k, fr in E.track(path, {k for k in ps if k[0] == gid}).items():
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
            ball = fr[snap]['ball']
            side = ps[k]['side']
            off0 = [v for kk, v in fr[snap].items() if kk != 'ball' and v[2] == side]
            sx = 1.0 if st.mean(v[0] for v in off0) < ball[0] else -1.0
            f2 = min(ids, key=lambda f: abs(f - (hand + 3)))
            b2 = fr[f2].get('ball')
            if b2 is None:
                continue
            car = min((x for x, v in fr[f2].items() if x != 'ball' and v[2] == side),
                      key=lambda x: math.hypot(fr[f2][x][0] - b2[0], fr[f2][x][1] - b2[1]))
            last = max(f for f in ids if f <= end and car in fr[f])
            out = 1.0 if fr[last][car][1] >= fr[hand][car][1] else -1.0
            turn = None
            for f in range(hand + 1, end):
                if f - 1 not in fr or f + 1 not in fr or car not in fr[f - 1] or car not in fr[f + 1]:
                    continue
                vx = sx * (fr[f + 1][car][0] - fr[f - 1][car][0]) / 0.2
                vy = out * (fr[f + 1][car][1] - fr[f - 1][car][1]) / 0.2
                if vx > abs(vy) and math.hypot(vx, vy) > 2.0:
                    turn = f
                    break
            if turn is None:
                continue
            P = lambda v: (out * (v[1] - ball[1]), sx * (v[0] - ball[0]))
            fx = fr[turn]
            back = P(fx[car])
            offs = [P(v) for kk, v in fx.items() if kk not in ('ball', car) and v[2] == side]
            dfns = [P(v) for kk, v in fx.items() if kk != 'ball' and v[2] != side]
            ols = [P(v) for kk, v in fx.items() if kk != 'ball' and v[2] == side and pos.get(kk) in OL_POS]
            row = atTurn(back, offs, dfns, ols)
            row['t'] = (turn - hand) * 0.1
            row['yards'] = ps[k]['yards']
            rows.append(row)
    report(rows, 'NFL' + (' from ' + form if form else ''))


def sim(n=300, seed=7, form=None):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import field_state as FS
    import initiative as I
    import realrun_check as RN
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        off, dfn = RN.carry(rng)
        side = 'left' if rng.random() < 0.5 else 'right'
        out = -1.0 if side == 'left' else 1.0
        s = {}

        def obs(field, phase, _s=s):
            if 'row' in _s or field.ballCarrier != 'rb':
                return
            b = field.get('rb')
            if 'hand' not in _s:
                _s['hand'] = field.clock
            if b.vxs > abs(b.vys) and math.hypot(b.vxs, b.vys) > 2.0 and field.clock > _s['hand'] + 0.05:
                P = lambda m: (out * m.y, m.x - field.los)
                offs = [P(m) for m in field.side(FS.OFFENSE) if m.slot != 'rb']
                dfns = [P(m) for m in field.side(FS.DEFENSE)]
                ols = [P(m) for m in field.side(FS.OFFENSE) if m.slot in FS.OFFENSE_LINE]
                row = atTurn(P(b), offs, dfns, ols)
                row['t'] = field.clock - _s['hand']
                _s['row'] = row
        r = I.resolveRun(off, dfn, gap='D-' + side, concept='sweep', rng=rng, observer=obs,
                         formation=form or os.environ.get('SWEEP_FORM') or rng.choice(FS.RUN_FORMATIONS))
        if 'row' in s:
            s['row']['yards'] = float(r['yards'])
            rows.append(s['row'])
    report(rows, 'sim sweeps' + (' from ' + form if form else ''))


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 300, int(a[2]) if len(a) > 2 else 7, a[3] if len(a) > 3 else None)
    else:
        nfl(int(a[1]) if len(a) > 1 else 999, a[2] if len(a) > 2 else None)
