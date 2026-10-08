"""Half a second before a run's first contact: was the runner aimed at a man or at a seam -- NFL designed runs (Big Data
Bowl 2019, 2017 weeks 1-6, licensed, local reference only) against the sim, measured the same way.

First contact as in `bdb2019_first_contact.py` (a defender within 1.0 yard of the carrier, after the handoff). At
`LEAD` seconds before it, along the runner's line of run (his velocity then):
  * the man who makes the first contact -- his angle off that line and his offset across it, in yards;
  * the defenders ahead of him (0-5 yards along the line, either side): is the nearest of them ON his line (offset under
    `ON_LINE` yards -- aimed at a man) or is the line clear of all of them (a seam);
  * how far the runner's heading turned between then and the contact.
Usage: python tools/nfl_reference/bdb2019_seam.py nfl [games] | sim [carries] [seed]   (run from the repo root)"""
import collections, csv, glob, math, os, random, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
CONTACT = 1.0
LEAD = 0.5
ON_LINE = 1.0
AHEAD = 5.0


def q(v):
    v = sorted(x for x in v if x is not None)
    return 'p25 %.1f p50 %.1f p75 %.1f' % (v[len(v) // 4], v[len(v) // 2], v[3 * len(v) // 4]) if v else '-'


def measure(cx, cy, vx, vy, defs, hitId, cvx2, cvy2, hitV=None):
    """defs: {id: (x, y)} at LEAD before contact; `hitV` the tackler's velocity then; returns the row."""
    sp = math.hypot(vx, vy)
    if sp < 0.5:
        return None
    ux, uy = vx / sp, vy / sp
    row = {'speed': sp}
    if hitId in defs:
        hx, hy = defs[hitId][0] - cx, defs[hitId][1] - cy
        d = math.hypot(hx, hy) or 1e-6
        row['hitAng'] = math.degrees(math.acos(max(-1.0, min(1.0, (hx * ux + hy * uy) / d))))
        row['hitOff'] = abs(-hx * uy + hy * ux)
        row['hitDist'] = d
        if hitV is not None:
            tvx, tvy = hitV
            ts = math.hypot(tvx, tvy)
            row['tSpeed'] = ts
            # how directly he is running at the runner: his heading against the line from him to the runner
            if ts > 0.5:
                row['tHead'] = math.degrees(math.acos(max(-1.0, min(1.0, (tvx * -hx + tvy * -hy) / (ts * d)))))
            row['closing'] = ((tvx - vx) * -hx + (tvy - vy) * -hy) / d
    ahead = []
    for k, (x, y) in defs.items():
        rx, ry = x - cx, y - cy
        along = rx * ux + ry * uy
        if 0.0 < along <= AHEAD:
            ahead.append((along, abs(-rx * uy + ry * ux)))
    if ahead:
        row['onLine'] = min(ahead)[1] < ON_LINE                     # the nearest man ahead is on his line
        row['anyOnLine'] = any(off < ON_LINE for _a, off in ahead)
        row['nAhead'] = len(ahead)
    s2 = math.hypot(cvx2, cvy2)
    if s2 > 0.5:
        row['turn'] = math.degrees(math.acos(max(-1.0, min(1.0, (cvx2 * ux + cvy2 * uy) / s2))))
    return row


def report(name, rows):
    print('== %s: %d runs with a first contact and a line of run %.1f s before it' % (name, len(rows), LEAD))
    a = [r for r in rows if 'hitAng' in r]
    print('  the man who makes first contact, %.1f s before: angle off his line %s deg | offset across it %s yd | %s yd away' % (
        LEAD, q([r['hitAng'] for r in a]), q([r['hitOff'] for r in a]), q([r['hitDist'] for r in a])))
    print('      on his line (offset under %.0f yd) %d%%, within 45 deg of it %d%%' % (
        ON_LINE, 100 * sum(1 for r in a if r['hitOff'] < ON_LINE) // max(1, len(a)),
        100 * sum(1 for r in a if r['hitAng'] < 45) // max(1, len(a))))
    b = [r for r in rows if 'onLine' in r]
    print('  defenders 0-%.0f yd ahead: the NEAREST on his line %d%% | any of them on it %d%% | nobody ahead %d%% | men ahead p50 %d' % (
        AHEAD, 100 * sum(1 for r in b if r['onLine']) // max(1, len(b)), 100 * sum(1 for r in b if r['anyOnLine']) // max(1, len(b)),
        100 * (len(rows) - len(b)) // max(1, len(rows)), st.median(r['nAhead'] for r in b) if b else 0))
    v = [r for r in rows if 'tSpeed' in r]
    if v:
        print('  the tackler then: %s yd/s | heading off the line to the runner %s deg (under 20: %d%%) | closing %s yd/s' % (
            q([r['tSpeed'] for r in v]), q([r.get('tHead') for r in v]),
            100 * sum(1 for r in v if r.get('tHead') is not None and r['tHead'] < 20) // len(v), q([r['closing'] for r in v])))
    t = [r['turn'] for r in rows if 'turn' in r]
    print('  his heading turned %s deg in the last %.1f s | runner %s yd/s then' % (q(t), LEAD, q([r['speed'] for r in rows])))


def nfl(nGames=999):
    import bdb2019_end_runs as E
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
            if snap is None or hand is None:
                continue
            end = min((ev[e] for e in ('tackle', 'out_of_bounds', 'touchdown') if e in ev), default=ids[-1])
            side = p['side']
            f2 = min(ids, key=lambda f: abs(f - (hand + 3)))
            b2 = fr[f2].get('ball')
            if b2 is None:
                continue
            car = min((x for x, v in fr[f2].items() if x != 'ball' and v[2] == side),
                      key=lambda x: math.hypot(fr[f2][x][0] - b2[0], fr[f2][x][1] - b2[1]))
            for f in ids:
                if f < hand or f > end or car not in fr[f]:
                    continue
                cx, cy = fr[f][car][:2]
                hit = next((x for x, v in fr[f].items() if x != 'ball' and v[2] != side
                            and math.hypot(v[0] - cx, v[1] - cy) <= CONTACT), None)
                if hit is None:
                    continue
                f0 = f - int(LEAD * 10)
                if f0 - 1 not in fr or car not in fr[f0] or car not in fr[f0 - 1] or car not in fr.get(f - 1, {}):
                    break
                x0, y0 = fr[f0][car][:2]
                vx, vy = (x0 - fr[f0 - 1][car][0]) * 10.0, (y0 - fr[f0 - 1][car][1]) * 10.0
                v2x, v2y = (cx - fr[f - 1][car][0]) * 10.0, (cy - fr[f - 1][car][1]) * 10.0
                defs = {x: v[:2] for x, v in fr[f0].items() if x != 'ball' and v[2] != side}
                hv = None
                if hit in fr[f0] and hit in fr[f0 - 1]:
                    hv = ((fr[f0][hit][0] - fr[f0 - 1][hit][0]) * 10.0, (fr[f0][hit][1] - fr[f0 - 1][hit][1]) * 10.0)
                r = measure(x0, y0, vx, vy, defs, hit, v2x, v2y, hv)
                if r:
                    rows.append(r)
                break
    report('NFL', rows)


def sim(n=2000, seed=7):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import realrun_check as RR
    import initiative as I
    import field_state as FS
    rec = {}
    orig = FS.FieldState.step

    def step(self, *a, **k):
        pre = {m.slot: (m.x, m.y, m.vxs, m.vys, m.side) for m in self.actors.values()}
        r = orig(self, *a, **k)
        hist = rec.setdefault('hist', [])
        hist.append((self.clock, pre))
        if self.ballCarrier == 'rb' and 'hand' not in rec:
            rec['hand'] = self.clock
        if 'hand' in rec and 'row' not in rec and self.ballCarrier == 'rb':
            c = self.get('rb')
            hit = next((d.slot for d in self.side(FS.DEFENSE) if math.hypot(d.x - c.x, d.y - c.y) <= CONTACT), None)
            if hit is not None:
                then = [h for h in hist if h[0] <= self.clock - LEAD + 1e-9]
                if then and 'rb' in then[-1][1]:
                    snap0 = then[-1][1]
                    x0, y0, vx, vy, _s = snap0['rb']
                    defs = {s: (v[0], v[1]) for s, v in snap0.items() if v[4] == FS.DEFENSE}
                    now = pre.get('rb', (c.x, c.y, c.vxs, c.vys, None))
                    hv = (snap0[hit][2], snap0[hit][3]) if hit in snap0 else None
                    rec['row'] = measure(x0, y0, vx, vy, defs, hit, now[2], now[3], hv)
                else:
                    rec['row'] = None
        return r

    FS.FieldState.step = step
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        rec.clear()
        off, dfn = RR.carry(rng)
        gap, concept = (off['call'][0], off['call'][1]) if off.get('call') else (FS.GAP_ORDER[i % 6], 'inside')
        I.resolveRun(off, dfn, gap=gap, concept=concept, rng=rng, formation=rng.choice(FS.RUN_FORMATIONS))
        if rec.get('row'):
            rows.append(rec['row'])
    FS.FieldState.step = orig
    report('sim', rows)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 2000, int(a[2]) if len(a) > 2 else 7)
    else:
        nfl(int(a[1]) if len(a) > 1 else 999)
