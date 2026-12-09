"""Where a run first meets a defender -- NFL designed runs (Big Data Bowl 2019, 2017 weeks 1-6, every player tracked,
licensed, local reference only) against the sim, measured the same way.

FIRST CONTACT is the first moment after the handoff a defender is within `CONTACT` yards of the carrier (centre to
centre). At it: seconds since the handoff, the carrier's depth past the line, the defender's group (line / linebacker /
back), and whether he came FREE -- no offensive player other than the carrier within `BLOCKED` yards of him at any
moment in the half second before. Then the run's yards, and yards after contact. Reported as shares, stuff rates (yards
<= 0) and gains, by where contact came and by free or blocked.
Usage: python tools/nfl_reference/bdb2019_first_contact.py nfl [games] | sim [carries] [seed] | league GAMES SEED SRC [OUT.json]   (run from the repo root)"""
import collections, csv, glob, json, math, os, random, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
CONTACT = 1.0
BLOCKED = 1.2
BEFORE = 0.5
GROUP = {'DE': 'line', 'DT': 'line', 'NT': 'line', 'ILB': 'linebacker', 'MLB': 'linebacker', 'OLB': 'linebacker',
         'LB': 'linebacker', 'CB': 'back', 'SS': 'back', 'FS': 'back', 'S': 'back', 'DB': 'back'}
DEPTHS = ((-99, -1.0), (-1.0, 0.0), (0.0, 2.0), (2.0, 5.0), (5.0, 99))


def _kin(cx, cy, cvx, cvy, tx, ty, tvx, tvy):
    """At contact: carrier speed, tackler speed, closing speed, and the tackler's angle off the carrier's heading
    (0 = square in his path, 180 = dead behind)."""
    dx, dy = tx - cx, ty - cy
    d = math.hypot(dx, dy) or 1e-6
    cs, ts = math.hypot(cvx, cvy), math.hypot(tvx, tvy)
    closing = ((tvx - cvx) * -dx + (tvy - cvy) * -dy) / d
    ang = math.degrees(math.acos(max(-1.0, min(1.0, (dx * cvx + dy * cvy) / (d * cs))))) if cs > 0.3 else None
    return (cs, ts, closing, ang)


def _q3(v):
    v = sorted(x for x in v if x is not None)
    return 'p25 %+.1f p50 %+.1f p75 %+.1f' % (v[len(v) // 4], v[len(v) // 2], v[3 * len(v) // 4]) if v else '-'


def report(name, rows):
    n = len(rows)
    print('== %s: %d runs | stuffed %.1f%% | ypc %.2f | no contact before the end %.0f%%' % (
        name, n, 100 * sum(1 for r in rows if r['yds'] <= 0) / n, st.mean(r['yds'] for r in rows),
        100 * sum(1 for r in rows if r['t'] is None) / n))
    c = [r for r in rows if r['t'] is not None]
    if not c:
        return
    print('  first contact %.2f s after the handoff (p50), at %.1f yd past the line (p50); %d%% by a FREE man' % (
        st.median(r['t'] for r in c), st.median(r['depth'] for r in c), 100 * sum(1 for r in c if r['free']) // len(c)))
    for lo, hi in DEPTHS:
        g = [r for r in c if lo <= r['depth'] < hi]
        if g:
            print('  contact %+4.0f to %-4s yd: %5.1f%% of runs | stuffed %5.1f%% | after contact p50 %4.1f yd | free %3d%% | %s' % (
                lo if lo > -90 else -9, ('%+.0f' % hi) if hi < 90 else '+', 100 * len(g) / n,
                100 * sum(1 for r in g if r['yds'] <= 0) / len(g), st.median(r['after'] for r in g),
                100 * sum(1 for r in g if r['free']) // len(g),
                ' '.join('%s %d%%' % (k, 100 * v // len(g)) for k, v in collections.Counter(r['grp'] for r in g).most_common())))
    for lbl, f in (('free', lambda r: r['free']), ('blocked', lambda r: not r['free'])):
        g = [r for r in c if f(r) and r.get('ddepth') is not None]
        st_ = [r for r in g if r['yds'] <= 0]
        if g:
            print('  %-7s contact: the defender %s yd past the line, the runner %s | on stuffed runs: defender %s, runner %s' % (
                lbl, _q3([r['ddepth'] for r in g]), _q3([r['depth'] for r in g]),
                _q3([r['ddepth'] for r in st_]), _q3([r['depth'] for r in st_])))
    print('  yards after contact, by closing speed at contact:')
    for lo, hi in ((-99, 2.0), (2.0, 4.0), (4.0, 6.0), (6.0, 99)):
        for lbl, f in (('free', lambda r: r['free']), ('blocked', lambda r: not r['free'])):
            g = [r for r in c if f(r) and r.get('kin') and lo <= r['kin'][2] < hi]
            if len(g) >= 15:
                print('    closing %4s-%-4s yd/s %-7s %5.1f%% of runs | after contact p50 %4.1f yd | stuffed %5.1f%%' % (
                    '<' if lo < -90 else '%.0f' % lo, ('%.0f' % hi) if hi < 90 else '+', lbl, 100 * len(g) / n,
                    st.median(r['after'] for r in g), 100 * sum(1 for r in g if r['yds'] <= 0) / len(g)))
    for lbl, f in (('free', lambda r: r['free']), ('blocked', lambda r: not r['free'])):
        g = [r for r in c if f(r) and r.get('kin')]
        if g:
            k = [r['kin'] for r in g]
            angs = [x[3] for x in k if x[3] is not None]
            print('  %-7s at contact: carrier %.1f yd/s, tackler %.1f yd/s, closing %.1f yd/s (p50) | tackler within 45 deg of his path %d%%, 45-135 %d%%, behind %d%%' % (
                lbl, st.median(x[0] for x in k), st.median(x[1] for x in k), st.median(x[2] for x in k),
                100 * sum(1 for a in angs if a < 45) // max(1, len(angs)), 100 * sum(1 for a in angs if 45 <= a < 135) // max(1, len(angs)),
                100 * sum(1 for a in angs if a >= 135) // max(1, len(angs))))
    for lbl, f in (('free', lambda r: r['free']), ('blocked', lambda r: not r['free'])):
        g = [r for r in c if f(r)]
        if g:
            td = [r['toDown'] for r in g if r.get('toDown') is not None]
            print('  first contact by a %-7s man: %5.1f%% of runs | stuffed %5.1f%% | at %+.1f yd p50 | after contact p50 %.1f | to the tackle %s s' % (
                lbl, 100 * len(g) / n, 100 * sum(1 for r in g if r['yds'] <= 0) / len(g),
                st.median(r['depth'] for r in g), st.median(r['after'] for r in g),
                ('p50 %.1f (p25 %.1f p75 %.1f)' % (st.median(td), sorted(td)[len(td) // 4], sorted(td)[3 * len(td) // 4])) if td else '-'))


def nfl(nGames=999):
    import bdb2019_end_runs as E
    pos = {r['nflId']: r['PositionAbbr'] for r in csv.DictReader(open(os.path.join(E.D, 'players.csv')))}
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
            ball = fr[snap]['ball']
            side = p['side']
            off = [v for kk, v in fr[snap].items() if kk != 'ball' and v[2] == side]
            sx = 1.0 if st.mean(v[0] for v in off) < ball[0] else -1.0
            los = ball[0]
            f2 = min(ids, key=lambda f: abs(f - (hand + 3)))
            b2 = fr[f2].get('ball')
            if b2 is None:
                continue
            car = min((x for x, v in fr[f2].items() if x != 'ball' and v[2] == side),
                      key=lambda x: math.hypot(fr[f2][x][0] - b2[0], fr[f2][x][1] - b2[1]))
            row = {'t': None, 'depth': None, 'grp': None, 'free': None, 'after': None, 'yds': p['yards'], 'toDown': None,
                   'kin': None}
            for f in ids:
                if f < hand or f > end or car not in fr[f]:
                    continue
                cx, cy = fr[f][car][0], fr[f][car][1]
                hit = None
                for x, v in fr[f].items():
                    if x == 'ball' or v[2] == side:
                        continue
                    if math.hypot(v[0] - cx, v[1] - cy) <= CONTACT:
                        hit = x
                        break
                if hit is None:
                    continue
                free = True
                for g in ids:
                    if f - int(BEFORE * 10) <= g <= f and hit in fr[g]:
                        hx, hy = fr[g][hit][0], fr[g][hit][1]
                        if any(m != car and m != 'ball' and v[2] == side and math.hypot(v[0] - hx, v[1] - hy) <= BLOCKED
                               for m, v in fr[g].items()):
                            free = False
                            break
                depth = (cx - los) * sx
                g0 = f - 1
                if g0 in fr and car in fr[g0] and hit in fr[g0]:
                    cvx, cvy = (cx - fr[g0][car][0]) * 10.0, (cy - fr[g0][car][1]) * 10.0
                    hx, hy = fr[f][hit][0], fr[f][hit][1]
                    tvx, tvy = (hx - fr[g0][hit][0]) * 10.0, (hy - fr[g0][hit][1]) * 10.0
                    row.update(kin=_kin(cx, cy, cvx, cvy, hx, hy, tvx, tvy))
                row.update(ddepth=(fr[f][hit][0] - los) * sx, t=(f - hand) / 10.0, depth=depth, grp=GROUP.get(pos.get(hit, ''), 'other'), free=free,
                           after=p['yards'] - depth, toDown=((ev['tackle'] - f) / 10.0) if 'tackle' in ev else None)
                break
            rows.append(row)
    report('NFL', rows)


def _install(FS, rec):
    """Watch every field step for the run's first contact; returns the original step to put back."""
    orig = FS.FieldState.step

    def step(self, *a, **k):
        # velocities BEFORE the step: the collision at contact merges the two men's, so read them going in
        rec['pre'] = {m.slot: (m.x, m.y, m.vxs, m.vys) for m in self.actors.values()}
        r = orig(self, *a, **k)
        hist = rec.setdefault('hist', [])
        hist.append((self.clock, {m.slot: (m.x, m.y, m.side) for m in self.actors.values()}))
        if self.ballCarrier == 'rb' and 'hand' not in rec:
            rec['hand'] = self.clock
        if 'hand' in rec and 'hit' not in rec and self.ballCarrier == 'rb':
            c = self.get('rb')
            for d in self.side(FS.DEFENSE):
                if math.hypot(d.x - c.x, d.y - c.y) <= CONTACT:
                    free = True
                    for t, snap in hist:
                        if t < self.clock - BEFORE - 1e-9 or d.slot not in snap:
                            continue
                        hx, hy = snap[d.slot][0], snap[d.slot][1]
                        if any(s != 'rb' and v[2] == FS.OFFENSE and math.hypot(v[0] - hx, v[1] - hy) <= BLOCKED
                               for s, v in snap.items()):
                            free = False
                            break
                    grp = 'line' if d.slot.startswith('dl') else ('linebacker' if d.slot in ('lb', 'de') else 'back')
                    rec['hit'] = dict(ddepth=d.x - self.los, t=self.clock - rec['hand'], depth=c.x - self.los, grp=grp, free=free,
                                      kin=_kin(*rec['pre'].get('rb', (c.x, c.y, c.vxs, c.vys)),
                                               *rec['pre'].get(d.slot, (d.x, d.y, d.vxs, d.vys))))
                    break
        return r

    FS.FieldState.step = step
    return orig


def _row(h, yards):
    return {'ddepth': h.get('ddepth') if h else None, 'kin': h.get('kin') if h else None,
            't': h['t'] if h else None, 'depth': h['depth'] if h else None, 'grp': h['grp'] if h else None,
            'free': h['free'] if h else None, 'after': (yards - h['depth']) if h else None, 'yds': yards}


def sim(n=2000, seed=7):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import realrun_check as RR
    import initiative as I
    import field_state as FS
    rec = {}
    orig = _install(FS, rec)
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        rec.clear()
        off, dfn = RR.carry(rng)
        gap, concept = (off['call'][0], off['call'][1]) if off.get('call') else (FS.GAP_ORDER[i % 6], 'inside')
        r = I.resolveRun(off, dfn, gap=gap, concept=concept, rng=rng, formation=rng.choice(FS.RUN_FORMATIONS))
        rows.append(_row(rec.get('hit'), r['yards']))
    FS.FieldState.step = orig
    report('sim', rows)


def league(games, seed, src, out=None):
    """The real league (`parity_check.py physical`): every handoff, measured as above."""
    sys.path.insert(0, os.getcwd()); sys.path.insert(0, os.path.join(os.getcwd(), 'tools'))
    import logging; logging.disable(logging.CRITICAL)
    import initiative as I
    import field_state as FS
    rec, rows = {}, []
    _install(FS, rec)
    oRun = I.resolveRun

    def resolveRun(*a, **k):
        rec.clear()
        r = oRun(*a, **k)
        if 'hand' in rec and isinstance(r, dict) and r.get('yards') is not None:
            rows.append(_row(rec.get('hit'), r['yards']))
        rec.clear()
        return r
    I.resolveRun = resolveRun
    import parity_check as PCK
    PCK.play('physical', games, seed, '/dev/null', src)
    if out:
        json.dump(rows, open(out, 'w'))
    report('league', rows)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['league']:
        league(int(a[1]), int(a[2]), a[3], a[4] if len(a) > 4 else None)
    elif a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 2000, int(a[2]) if len(a) > 2 else 7)
    else:
        nfl(int(a[1]) if len(a) > 1 else 999)
