"""One report for both sides of the pass-protection comparison (`bdb_protection.py`, `sim_protection.py`),
so the NFL and the sim are printed from the same code and cannot be summarised differently."""
import collections


def q(v, ps=(10, 25, 50, 75, 90)):
    v = sorted(x for x in v if x is not None)
    if not v:
        return '-'
    return ' '.join('p%d %.1f' % (p, v[min(len(v) - 1, int(len(v) * p / 100))]) for p in ps)


def pct(n, d):
    return '%.0f%%' % (100.0 * n / d) if d else '-'


def report(name, results):
    n = len(results)
    print('== %s: %d dropbacks' % (name, n))
    ends = collections.Counter(r['end'] for r in results)
    print('  ended: ' + '  '.join('%s %s' % (k, pct(v, n)) for k, v in ends.most_common()))
    print('  dropback seconds      ' + q([r['secs'] for r in results]))
    print('  QB depth at the end   ' + q([r['qbDepth'] for r in results]))
    pr = [r['pressure'] for r in results if r.get('pressure')]
    print('  pressured (a rusher within 2 yds): %s, at %s' % (pct(len(pr), n), q([p['t'] for p in pr])))
    if pr:
        # what a pressured quarterback ends up doing, and how long he lasts after the first man gets within two yards
        pe = [r for r in results if r.get('pressure')]
        ec = collections.Counter(r['end'] for r in pe)
        print('    pressured, ended: ' + '  '.join('%s %s' % (k, pct(v, len(pe))) for k, v in ec.most_common())
              + '   | seconds from pressure to the end ' + q([r['secs'] - r['pressure']['t'] for r in pe], (25, 50, 75)))
        up = [r for r in results if not r.get('pressure')]
        uc = collections.Counter(r['end'] for r in up)
        print('    not pressured, ended: ' + '  '.join('%s %s' % (k, pct(v, len(up))) for k, v in uc.most_common()))
        for key, lab in (('edge', 'lined up on the edge'), ('blocked', 'was blocked by somebody')):
            print('    pressuring man %-26s %s' % (lab, pct(sum(1 for p in pr if p[key]), len(pr))))
        fr = collections.Counter(p['from'] for p in pr)
        print('    came from:  ' + '  '.join('%s %s' % (k, pct(fr[k], len(pr))) for k in ('front', 'side', 'behind')))
        for edge in (True, False):
            g = [p for p in pr if p['edge'] == edge]
            if g:
                f2 = collections.Counter(p['from'] for p in g)
                print('      %-8s %4d  ' % ('edge' if edge else 'inside', len(g))
                      + '  '.join('%s %s' % (k, pct(f2[k], len(g))) for k in ('front', 'side', 'behind'))
                      + '   at ' + q([p['t'] for p in g], (25, 50, 75)))
    bl = [b for r in results for b in r.get('blocks', ())]
    if bl:
        print('  blocks: %d pairs' % len(bl))
        for edge in (True, False):
            g = [b for b in bl if b['edge'] == edge]
            if not g:
                continue
            beat = [b for b in g if b['beat']]
            sides = collections.Counter(b['beat'] for b in beat)
            print('    %-7s first contact at %s' % ('edge' if edge else 'inside', q([b['firstAt'] for b in g], (25, 50, 75))))
            print('    %-7s contact s %s | got past %s at %s | %s' % (
                'edge' if edge else 'inside', q([b['contact'] for b in g], (25, 50, 75)), pct(len(beat), len(g)),
                q([b['beatAt'] for b in beat], (25, 50, 75)),
                '  '.join('%s %s' % (k, pct(sides[k], len(beat))) for k in ('inside', 'outside'))))


def edgeReport(name, results):
    """The edge rush over time: medians at each sampled moment, over edge rushers still in the play.
    Depth is from the line of scrimmage (- = behind it); 'wide' is how far outside his tackle's
    alignment he is (+ = outside)."""
    paths = [p for r in results for p in r.get('edgePaths', ())]
    print('== %s edge rush paths (%d rushers)' % (name, len(paths)))
    times = sorted({float(t) for p in paths for t in p})
    import statistics as st
    for T in times:
        rows = [p.get(T, p.get(str(T))) for p in paths]
        rows = [r for r in rows if r]
        if len(rows) < 20:
            continue
        med = lambda k: st.median([r[k] for r in rows if r.get(k) is not None]) if any(r.get(k) is not None for r in rows) else float('nan')
        print('  t %.1f  n %4d  rusher depth %+5.1f wide %+5.1f | blocker depth %+5.1f wide %+5.1f | QB depth %+5.1f | rusher to QB %4.1f' % (
            T, len(rows), med('rDepth'), med('rWide'), med('bDepth'), med('bWide'), med('qbDepth'), med('toQb')))


def ringReport(name, results):
    """The pocket: median depth of each line position, and its distance from the quarterback, over time."""
    import statistics as st
    rows = [r for res in results for r in res.get('ring', ())]
    print('== %s pocket (line depth from the LOS / distance to the QB)' % name)
    for grp in ('tackle', 'guard', 'center'):
        g = [r for r in rows if r['grp'] == grp]
        cells = []
        for T in (0.5, 1.0, 1.5, 2.0, 2.5, 3.0):
            v = [r.get(T, r.get(str(T))) for r in g]
            v = [x for x in v if x]
            if len(v) >= 20:
                cells.append('t%.1f %+.1f/%.1f' % (T, st.median(x['depth'] for x in v), st.median(x['toQb'] for x in v)))
        print('  %-7s %s' % (grp, '  '.join(cells)))


def alignReport(name, results):
    """Where everybody lined up at the snap."""
    al = [r['align'] for r in results if r.get('align')]
    print('== %s alignment at the snap (%d dropbacks)' % (name, len(al)))
    print('  QB depth              ' + q([a['qbDepth'] for a in al]))
    print('  tackles\' width        ' + q([a['box'] for a in al]))
    rush = [x for a in al for x in a['rush']]
    for edge in (True, False):
        g = [x for x in rush if x['edge'] == edge]
        if g:
            print('  %-7s rushers %4d  depth %s | outside the tackle %s' % (
                'edge' if edge else 'inside', len(g), q([x['depth'] for x in g], (25, 50, 75)),
                q([x['outside'] for x in g], (25, 50, 75))))
    ol = [x for a in al for x in a.get('ol', ())]
    for grp in ('tackle', 'guard', 'center'):
        g = [x for x in ol if x['grp'] == grp]
        if g:
            print('  %-7s linemen %4d  depth %s | width %s' % (
                grp, len(g), q([x['depth'] for x in g], (10, 25, 50, 75, 90)), q([x['width'] for x in g], (25, 50, 75))))
    per = [sum(1 for x in a['rush']) for a in al]
    print('  rushers per dropback  ' + q(per, (10, 50, 90)))


def doubleReport(name, results):
    """How many different blockers took each rusher over the dropback (a double team is two)."""
    print('== %s double teams (blockers on each rusher over the dropback)' % name)
    for edge, lab in ((False, 'inside'), (True, 'edge')):
        ns = [d['n'] for r in results for d in r.get('doubles', ()) if d['edge'] == edge]
        if ns:
            print('  %-6s rushers %5d  blockers 0/1/2/3+: %s' % (
                lab, len(ns), ' '.join(pct(sum(1 for x in ns if min(x, 3) == k), len(ns)) for k in range(4))))


RESPONSE_WINDOW = 0.5     # seconds after first pressure that the quarterback's response is read over
RESPONSE_MOVE = 0.5       # yards: less than this either way is not a move in that direction


def respond(qbPath, rPath, t0, box, blockerPaths=()):
    """What the quarterback does after first pressure. `qbPath` / `rPath`: [(t, (depth, width))] for him and the man who
    pressured him, from the snap to the end of the dropback; `t0` the moment of first pressure; `box` his tackles' width.
    Shared by both sides so the NFL and the sim are read by the same code."""
    import math

    def at(path, t):
        best = None
        for tt, p in path:
            if best is None or abs(tt - t) < abs(best[0] - t):
                best = (tt, p)
        return best
    a0, b0 = at(qbPath, t0), at(rPath, t0)
    if a0 is None or b0 is None:
        return None
    tEnd = qbPath[-1][0]
    t1 = min(t0 + RESPONSE_WINDOW, tEnd)
    a1 = at(qbPath, t1)
    prev = at(qbPath, t0 - 0.2)
    dt = a1[0] - a0[0]
    q0, q1, r0 = a0[1], a1[1], b0[1]
    dx, dy = q1[0] - q0[0], q1[1] - q0[1]
    ax, ay = q0[0] - r0[0], q0[1] - r0[1]
    an = math.hypot(ax, ay) or 1.0
    away = (dx * ax + dy * ay) / an
    if dx >= RESPONSE_MOVE:
        kind = 'step up'
    elif dx <= -RESPONSE_MOVE:
        kind = 'drift back'
    elif abs(dy) >= RESPONSE_MOVE:
        kind = 'slide'
    else:
        kind = 'stand'
    qAt = dict(qbPath)

    def nearestBlocker(t):
        b = at(rPath, t)
        best = None
        for path in blockerPaths:
            m = at(path, t)
            if m is None or abs(m[0] - b[0]) > 0.11:
                continue
            d = math.hypot(m[1][0] - b[1][0], m[1][1] - b[1][1])
            best = d if best is None else min(best, d)
        return best
    held0 = nearestBlocker(t0)
    held1 = nearestBlocker(min(t0 + 0.3, tEnd))
    gaps = [math.hypot(p[0] - qAt[tt][0], p[1] - qAt[tt][1]) for tt, p in rPath if t0 <= tt <= t1 and tt in qAt]
    speed0 = (math.hypot(q0[0] - prev[1][0], q0[1] - prev[1][1]) / (a0[0] - prev[0])
              if prev is not None and a0[0] > prev[0] else None)
    return {'window': dt, 'kind': kind, 'up': dx, 'side': abs(dy), 'away': away,
            'speed': (math.hypot(dx, dy) / dt) if dt > 0 else None, 'speed0': speed0,
            'minGap': min(gaps) if gaps else None, 'gap0': math.hypot(ax, ay),
            'outside': abs(qbPath[-1][1][1]) > box, 'depth0': q0[0], 'held0': held0, 'held1': held1}


def responseReport(name, results):
    """The quarterback's response to first pressure (`respond`), split by how the dropback ended."""
    rs = [(r['end'], r['response'], r['secs'] - r['pressure']['t']) for r in results
          if r.get('pressure') and r.get('response')]
    print('== %s response to pressure (%d pressured dropbacks)' % (name, len(rs)))
    if not rs:
        return
    full = [x for x in rs if x[1]['window'] >= RESPONSE_WINDOW - 0.05]
    print('  lasted %.1f s past pressure: %s' % (RESPONSE_WINDOW, pct(len(full), len(rs))))
    for lab, g in (('all', rs), ('lasted', full)):
        if not g:
            continue
        k = collections.Counter(x[1]['kind'] for x in g)
        print('  %-7s %4d  ' % (lab, len(g)) + '  '.join('%s %s' % (kk, pct(k[kk], len(g)))
                                                    for kk in ('step up', 'drift back', 'slide', 'stand')))
        print('          moved away from the rusher %s yd | up %s | sideways %s | speed %s yd/s (at pressure %s)' % (
            q([x[1]['away'] for x in g], (25, 50, 75)), q([x[1]['up'] for x in g], (25, 50, 75)),
            q([x[1]['side'] for x in g], (25, 50, 75)), q([x[1]['speed'] for x in g], (25, 50, 75)),
            q([x[1]['speed0'] for x in g], (25, 50, 75))))
        print('          rusher at pressure %s yd, closest in the window %s; QB depth at pressure %s; '
              'ended outside the tackles %s' % (
                  q([x[1]['gap0'] for x in g], (25, 50, 75)), q([x[1]['minGap'] for x in g], (25, 50, 75)),
                  q([x[1]['depth0'] for x in g], (25, 50, 75)), pct(sum(x[1]['outside'] for x in g), len(g))))
    # how the pressure came: the pressuring man had already got past a man blocking him, he was still in front of the
    # man on him (the pocket coming back onto the passer), or nobody had blocked him
    kinds = collections.Counter()
    byEnd = collections.defaultdict(collections.Counter)
    for r in results:
        p = r.get('pressure')
        if not p or 'who' not in p:
            continue
        mine = [b for b in r.get('blocks', ()) if b.get('rusher') == p['who']]
        if not mine:
            k = 'unblocked'
        elif any(b['beatAt'] is not None and b['beatAt'] <= p['t'] + 1e-9 for b in mine):
            k = 'past his blocker'
        else:
            k = 'still in front of his blocker'
        kinds[k] += 1
        byEnd[r['end']][k] += 1
    tot = sum(kinds.values())
    if tot:
        order = ('still in front of his blocker', 'past his blocker', 'unblocked')
        print('  how the pressure came: ' + '  '.join('%s %s' % (k, pct(kinds[k], tot)) for k in order))
        for end in ('throw', 'sack'):
            c = byEnd[end]
            n = sum(c.values())
            if n:
                print('    ended in a %-6s ' % end + '  '.join('%s %s' % (k, pct(c[k], n)) for k in order))
        for k in order:
            n = sum(byEnd[e][k] for e in byEnd)
            if n:
                print('    %-30s sacked %s' % (k, pct(byEnd['sack'][k], n)))
    hb = [x for x in rs if x[1].get('held0') is not None]
    if hb:
        print('  the pressuring rusher\'s nearest blocker: at pressure %s yd (within 1.5: %s); 0.3 s later %s (within 1.5: %s)' % (
            q([x[1]['held0'] for x in hb], (25, 50, 75)), pct(sum(x[1]['held0'] <= 1.5 for x in hb), len(hb)),
            q([x[1]['held1'] for x in hb if x[1]['held1'] is not None], (25, 50, 75)),
            pct(sum(1 for x in hb if x[1]['held1'] is not None and x[1]['held1'] <= 1.5), len(hb))))
        for end in ('throw', 'sack'):
            g = [x for x in hb if x[0] == end and x[1]['held1'] is not None]
            if g:
                print('    ended in a %-6s blocker within 1.5 yd at pressure %s, 0.3 s later %s' % (
                    end, pct(sum(x[1]['held0'] <= 1.5 for x in g), len(g)), pct(sum(x[1]['held1'] <= 1.5 for x in g), len(g))))
    for end in ('throw', 'sack', 'scramble'):
        g = [x for x in rs if x[0] == end]
        if not g:
            continue
        k = collections.Counter(x[1]['kind'] for x in g)
        print('  ended in a %-8s %4d: ' % (end, len(g)) + '  '.join('%s %s' % (kk, pct(k[kk], len(g)))
                                                               for kk in ('step up', 'drift back', 'slide', 'stand'))
              + ' | away %s | seconds past pressure %s' % (q([x[1]['away'] for x in g], (50,)),
                                                          q([x[2] for x in g], (25, 50, 75))))


BEATEN_TIMES = (0.3, 0.6, 1.0)   # seconds after a rusher gets past his blocker that the pair is read at
STILL_ON = 1.5                   # yards: a blocker this close to his beaten man is still on him


def afterBeat(bPath, rPath, qPath, tBeat):
    """What happens after a rusher gets past his blocker at `tBeat`. Paths: [(t, (depth, width))] from the snap to the end
    of the dropback, for the blocker, the rusher and the quarterback. Shared by both sides."""
    import math

    def at(path, t):
        best = None
        for tt, p in path:
            if best is None or abs(tt - t) < abs(best[0] - t):
                best = (tt, p)
        return best if best is not None and abs(best[0] - t) <= 0.11 else None
    tEnd = min(bPath[-1][0], rPath[-1][0], qPath[-1][0])
    out = {'gap': {}}
    for dt in (0.0,) + BEATEN_TIMES:
        if tBeat + dt > tEnd + 1e-9:
            break
        b, r = at(bPath, tBeat + dt), at(rPath, tBeat + dt)
        if b is None or r is None:
            break
        out['gap'][dt] = math.hypot(b[1][0] - r[1][0], b[1][1] - r[1][1])
    r0, q0 = at(rPath, tBeat), at(qPath, tBeat)
    t1 = min(tBeat + 0.5, tEnd)
    r1, q1 = at(rPath, t1), at(qPath, t1)
    if r0 and q0 and r1 and q1 and t1 > tBeat + 0.2:
        d0 = math.hypot(r0[1][0] - q0[1][0], r0[1][1] - q0[1][1])
        d1 = math.hypot(r1[1][0] - q1[1][0], r1[1][1] - q1[1][1])
        out['closing'] = (d0 - d1) / (t1 - tBeat)
        out['toQb'] = d0
    pressured = None
    for tt, rp in rPath:
        if tt < tBeat:
            continue
        q = at(qPath, tt)
        if q and math.hypot(rp[0] - q[1][0], rp[1] - q[1][1]) <= 2.0:
            pressured = tt - tBeat
            break
    out['pressured'] = pressured
    return out


def beatenReport(name, results):
    """Blocks a rusher got past (`afterBeat`): does the blocker stay on him, and does it slow him."""
    bl = [b for r in results for b in r.get('blocks', ()) if b.get('after')]
    print('== %s beaten blocks (%d)' % (name, len(bl)))
    for edge in (True, False):
        g = [b for b in bl if b['edge'] == edge]
        if not g:
            continue
        cells = []
        for dt in BEATEN_TIMES:
            v = [b['after']['gap'][dt] for b in g if dt in b['after']['gap']]
            if v:
                cells.append('+%.1f s %s within %.1f (n %d, %s)' % (dt, pct(sum(x <= STILL_ON for x in v), len(v)), STILL_ON,
                                                                    len(v), q(v, (50,))))
        g0 = [b['after']['gap'][0.0] for b in g if 0.0 in b['after']['gap']]
        print('  %-6s %5d  at the beat %s | %s' % ('edge' if edge else 'inside', len(g), q(g0, (25, 50, 75)), ' | '.join(cells)))
        on = [b for b in g if b['after'].get('closing') is not None and 0.3 in b['after']['gap']]
        if on:
            att = [b for b in on if b['after']['gap'][0.3] <= STILL_ON]
            off = [b for b in on if b['after']['gap'][0.3] > STILL_ON]
            print('         rusher closing on the QB over 0.5 s (yd/s): blocker still on him at +0.3 %s (n %d) | off him %s (n %d)'
                  % (q([b['after']['closing'] for b in att], (25, 50, 75)), len(att),
                     q([b['after']['closing'] for b in off], (25, 50, 75)), len(off)))
            print('         went on to pressure the QB: blocker still on him %s, off him %s; distance to the QB at the beat %s' % (
                pct(sum(b['after']['pressured'] is not None for b in att), len(att)),
                pct(sum(b['after']['pressured'] is not None for b in off), len(off)),
                q([b['after']['toQb'] for b in on], (25, 50, 75))))


CLOSE_STEPS = (0.1, 0.2, 0.3, 0.5, 0.7, 1.0, 1.5)
REACH_YARDS = 1.0        # a rusher this close (centre to centre) has his hands on the passer or nearly


def closeIn(qbPath, rusherPaths, t0):
    """From first pressure at `t0`: the nearest rusher's distance to the passer at each of `CLOSE_STEPS` while the
    dropback lasts, and the first moment any rusher gets within `REACH_YARDS` (from the snap). Paths: [(t, (depth,
    width))]. Shared by both sides."""
    import math

    def at(path, t):
        best = None
        for tt, p in path:
            if best is None or abs(tt - t) < abs(best[0] - t):
                best = (tt, p)
        return best if best is not None and abs(best[0] - t) <= 0.06 else None
    tEnd = qbPath[-1][0]
    near = {}
    for dt in CLOSE_STEPS:
        t = t0 + dt
        if t > tEnd + 1e-9:
            break
        q = at(qbPath, t)
        if q is None:
            continue
        ds = [math.hypot(p[1][0] - q[1][0], p[1][1] - q[1][1]) for p in (at(rp, t) for rp in rusherPaths) if p]
        if ds:
            near[dt] = min(ds)
    reach = None
    for tt, qp in qbPath:
        for rp in rusherPaths:
            p = at(rp, tt)
            if p and math.hypot(p[1][0] - qp[0], p[1][1] - qp[1]) <= REACH_YARDS:
                reach = tt
                break
        if reach is not None:
            break
    return {'near': near, 'reach': reach, 'end': tEnd}


def closeInReport(name, results):
    """How the last two yards go (`closeIn`)."""
    rs = [r for r in results if r.get('close')]
    print('== %s the last two yards (%d pressured dropbacks)' % (name, len(rs)))
    for dt in CLOSE_STEPS:
        v = [r['close']['near'][dt] for r in rs if dt in r['close']['near']]
        if len(v) >= 20:
            print('  pressure +%.1f s  still going %4d  nearest rusher p25 %.1f p50 %.1f p75 %.1f  within reach %s' % (
                dt, len(v), *[sorted(v)[int(len(v) * p)] for p in (.25, .5, .75)], pct(sum(x <= REACH_YARDS for x in v), len(v))))
    allR = [r for r in results if r.get('reachInfo') is not None]
    reached = [r for r in allR if r['reachInfo']['reach'] is not None]
    if allR:
        print('  a rusher got within reach on %s of dropbacks' % pct(len(reached), len(allR)))
    if reached:
        ec = collections.Counter(r['end'] for r in reached)
        print('    then: ' + '  '.join('%s %s' % (k, pct(ec[k], len(reached))) for k in ('throw', 'sack', 'scramble')))
        for end in ('throw', 'sack', 'scramble'):
            g = [r['reachInfo']['end'] - r['reachInfo']['reach'] for r in reached if r['end'] == end]
            if g:
                print('    %-8s seconds from first reach to the end %s' % (end, q(g, (25, 50, 75))))
        sacks = [r for r in results if r['end'] == 'sack']
        if sacks:
            print('  sacks with a rusher within reach first: %s' % pct(sum(1 for r in sacks if r.get('reachInfo') and r['reachInfo']['reach'] is not None), len(sacks)))


LAST_YARD_TIMES = (0.0, 0.2, 0.4)
ARM_REACH = 1.2          # yards, centre to centre: a blocker this close can have his hands on the man


def lastYard(qbPath, rPath, blockerPaths, t0, engaged=None):
    """Where the pressuring rusher's nearest blocker is as he works the last two yards. At each of `LAST_YARD_TIMES`
    after first pressure: that blocker's distance to him, whether he is in arm's reach, and where he is on the rusher's
    line to the passer -- BETWEEN them (ahead of the rusher along that line, within a body's width of it), BESIDE him
    (level with him, off the line), or BEHIND him -- and how fast the rusher closes on the passer over the next 0.2 s.
    `engaged`: [(t, slot-or-None)] for the rusher (the sim only). Paths: [(t, (depth, width))]."""
    import math

    def at(path, t):
        best = None
        for tt, p in path:
            if best is None or abs(tt - t) < abs(best[0] - t):
                best = (tt, p)
        return best if best is not None and abs(best[0] - t) <= 0.06 else None
    tEnd = min(qbPath[-1][0], rPath[-1][0])
    out = {}
    for dt in LAST_YARD_TIMES:
        t = t0 + dt
        if t + 0.2 > tEnd + 1e-9:
            break
        q, r = at(qbPath, t), at(rPath, t)
        q2, r2 = at(qbPath, t + 0.2), at(rPath, t + 0.2)
        if not (q and r and q2 and r2):
            break
        rx, ry = r[1]
        lx, ly = q[1][0] - rx, q[1][1] - ry
        ln = math.hypot(lx, ly) or 1e-6
        ux, uy = lx / ln, ly / ln
        best = None
        for bp in blockerPaths:
            b = at(bp, t)
            if b is None:
                continue
            d = math.hypot(b[1][0] - rx, b[1][1] - ry)
            if best is None or d < best[0]:
                best = (d, b[1])
        if best is None:
            continue
        d, (bx, by) = best
        along = (bx - rx) * ux + (by - ry) * uy          # + toward the passer
        off = abs(-(bx - rx) * uy + (by - ry) * ux)       # off the line
        if along > 0.3 and along < ln and off <= 0.7:
            where = 'between'
        elif along >= -0.5:
            where = 'beside'
        else:
            where = 'behind'
        closing = (ln - math.hypot(q2[1][0] - r2[1][0], q2[1][1] - r2[1][1])) / 0.2
        eng = None
        if engaged:
            e = at(engaged, t)
            eng = e[1] if e else None
        out[dt] = {'d': d, 'reach': d <= ARM_REACH, 'where': where, 'closing': closing, 'toQb': ln,
                   'engaged': eng}
    return out


def lastYardReport(name, results):
    """The pressuring rusher's nearest blocker through the last two yards (`lastYard`)."""
    rs = [r['lastYard'] for r in results if r.get('lastYard')]
    print('== %s the last yard: the pressuring rusher\'s nearest blocker (%d)' % (name, len(rs)))
    for dt in LAST_YARD_TIMES:
        g = [x[dt] for x in rs if dt in x]
        if len(g) < 20:
            continue
        wh = collections.Counter(x['where'] for x in g)
        print('  pressure +%.1f s  n %4d  in arm\'s reach %s | between %s  beside %s  behind %s | blocker distance %s' % (
            dt, len(g), pct(sum(x['reach'] for x in g), len(g)), pct(wh['between'], len(g)), pct(wh['beside'], len(g)),
            pct(wh['behind'], len(g)), q([x['d'] for x in g], (25, 50, 75))))
        for w in ('between', 'beside', 'behind'):
            gw = [x for x in g if x['where'] == w]
            if len(gw) >= 10:
                rr = [x for x in gw if x['reach']]
                print('      %-8s rusher closing on the passer over 0.2 s p50 %+.1f yd/s (in reach %+.1f, n %d; out of reach %+.1f, n %d)' % (
                    w, sorted(x['closing'] for x in gw)[len(gw) // 2],
                    sorted(x['closing'] for x in rr)[len(rr) // 2] if rr else float('nan'), len(rr),
                    sorted(x['closing'] for x in gw if not x['reach'])[(len(gw) - len(rr)) // 2] if len(gw) > len(rr) else float('nan'),
                    len(gw) - len(rr)))
        if any(x['engaged'] is not None for x in g) or name == 'sim':
            inReach = [x for x in g if x['reach']]
            if inReach:
                print('      blocker in arm\'s reach but the rusher NOT engaged with anybody: %s' % pct(
                    sum(1 for x in inReach if not x['engaged']), len(inReach)))


LEVEL_TIMES = (0.0, 0.2, 0.4, 0.6)


def _where(b, r, q):
    """Where blocker `b` is on rusher `r`'s line to passer `q`: 'between', 'beside' or 'behind' (as `lastYard` reads it)."""
    import math
    lx, ly = q[0] - r[0], q[1] - r[1]
    ln = math.hypot(lx, ly) or 1e-6
    ux, uy = lx / ln, ly / ln
    along = (b[0] - r[0]) * ux + (b[1] - r[1]) * uy
    off = abs(-(b[0] - r[0]) * uy + (b[1] - r[1]) * ux)
    if 0.3 < along < ln and off <= 0.7:
        return 'between'
    return 'beside' if along >= -0.5 else 'behind'


def firstLevel(bPath, rPath, qPath, tFrom):
    """The first moment from `tFrom` the rusher is level with his blocker or past him, on the way to the passer: his
    position measured along the line from the blocker to the passer is no longer behind the blocker (the engine's
    `_shoulderPast`)."""
    qAt, rAt = dict(qPath), dict(rPath)
    for t, b in bPath:
        if t < tFrom or t not in qAt or t not in rAt:
            continue
        q, r = qAt[t], rAt[t]
        if (r[0] - b[0]) * (q[0] - b[0]) + (r[1] - b[1]) * (q[1] - b[1]) >= 0.0:
            return t
    return None


def afterLevel(bPath, rPath, qPath, tLevel):
    """What the blocker does once his man is level with him (`firstLevel`). Shared by both sides."""
    import math

    def at(path, t):
        best = None
        for tt, p in path:
            if best is None or abs(tt - t) < abs(best[0] - t):
                best = (tt, p)
        return best if best is not None and abs(best[0] - t) <= 0.06 else None

    def vel(path, t, h=0.1):
        a, b = at(path, t - h), at(path, t + h)
        if not a or not b or b[0] <= a[0]:
            return None
        return ((b[1][0] - a[1][0]) / (b[0] - a[0]), (b[1][1] - a[1][1]) / (b[0] - a[0]))
    out = {}
    for dt in LEVEL_TIMES:
        t = tLevel + dt
        b, r, q = at(bPath, t), at(rPath, t), at(qPath, t)
        vb, vr = vel(bPath, t), vel(rPath, t)
        if not (b and r and q and vb and vr):
            break
        sr = math.hypot(*vr)
        sb = math.hypot(*vb)
        match = ((vb[0] * vr[0] + vb[1] * vr[1]) / sr) if sr > 0.5 else None      # his speed the rusher's way
        gx, gy = q[1][0] - b[1][0], q[1][1] - b[1][1]
        gn = math.hypot(gx, gy) or 1e-6
        ground = (vb[0] * gx + vb[1] * gy) / gn                                    # + toward the passer: giving ground
        out[dt] = {'where': _where(b[1], r[1], q[1]), 'd': math.hypot(b[1][0] - r[1][0], b[1][1] - r[1][1]),
                   'sb': sb, 'sr': sr, 'match': match, 'ground': ground}
    return out


def levelReport(name, results):
    """Once his man is level with him (`afterLevel`): does the blocker stay beside him, and how."""
    import statistics as st
    bl = [b for r in results for b in r.get('blocks', ()) if b.get('level')]
    print('== %s once the rusher is level with his blocker (%d blocks)' % (name, len(bl)))
    for edge in (True, False):
        g = [b['level'] for b in bl if b['edge'] == edge]
        if not g:
            continue
        print('  %s (%d)' % ('edge' if edge else 'inside', len(g)))
        for dt in LEVEL_TIMES:
            v = [x[dt] for x in g if dt in x]
            if len(v) < 20:
                continue
            w = collections.Counter(x['where'] for x in v)
            ms = [x['match'] for x in v if x['match'] is not None]
            print('    +%.1f s n %5d  between %s beside %s behind %s | apart p50 %.1f | rusher %.1f yd/s, blocker %.1f, '
                  'blocker going the rusher\'s way %.1f | blocker toward the passer %+.1f' % (
                      dt, len(v), pct(w['between'], len(v)), pct(w['beside'], len(v)), pct(w['behind'], len(v)),
                      st.median(x['d'] for x in v), st.median(x['sr'] for x in v), st.median(x['sb'] for x in v),
                      st.median(ms) if ms else float('nan'), st.median(x['ground'] for x in v)))


def survivalReport(name, results):
    """How a block wears: of the blocks still holding (the rusher not yet level with his man, `firstLevel`) and still in a
    live dropback at the start of each second after first contact, the share where the rusher gets level within that
    second."""
    bl = [b for r in results for b in r.get('blocks', ()) if b.get('endAt') is not None]
    print('== %s how a block wears (%d blocks)' % (name, len(bl)))
    for edge in (True, False):
        g = [b for b in bl if b['edge'] == edge]
        cells = []
        for k in range(4):
            lo, hi = k, k + 1
            risk = [b for b in g if b['endAt'] - b['firstAt'] > lo
                    and (b['levelAt'] is None or b['levelAt'] - b['firstAt'] >= lo)]
            hit = [b for b in risk if b['levelAt'] is not None and b['levelAt'] - b['firstAt'] < hi]
            if len(risk) >= 20:
                cells.append('%d-%d s: %s of %d' % (lo, hi, pct(len(hit), len(risk)), len(risk)))
        print('  %-6s %s' % ('edge' if edge else 'inside', ' | '.join(cells)))


CONTACT_TIMES = (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)


def inContact(bPath, rPath, qPath, tFirst, tLevel, contactYards=1.5):
    """While a block is ON -- from first contact until the rusher is level (or the pair comes apart) -- how the pair moves:
    at each moment after first contact, the blocker's and the rusher's speed toward the passer (+ = toward him), how far
    apart they are, and the rusher's own speed. Shared by both sides."""
    import math

    def at(path, t):
        best = None
        for tt, p in path:
            if best is None or abs(tt - t) < abs(best[0] - t):
                best = (tt, p)
        return best if best is not None and abs(best[0] - t) <= 0.06 else None

    def vel(path, t, h=0.1):
        a, b = at(path, t - h), at(path, t + h)
        if not a or not b or b[0] <= a[0]:
            return None
        return ((b[1][0] - a[1][0]) / (b[0] - a[0]), (b[1][1] - a[1][1]) / (b[0] - a[0]))
    out = {}
    for dt in CONTACT_TIMES:
        t = tFirst + dt
        if tLevel is not None and t >= tLevel:
            break
        b, r, q = at(bPath, t), at(rPath, t), at(qPath, t)
        vb, vr = vel(bPath, t), vel(rPath, t)
        if not (b and r and q and vb and vr):
            break
        apart = math.hypot(b[1][0] - r[1][0], b[1][1] - r[1][1])
        if apart > contactYards:
            break
        def toward(p, v):
            gx, gy = q[1][0] - p[0], q[1][1] - p[1]
            gn = math.hypot(gx, gy) or 1e-6
            return (v[0] * gx + v[1] * gy) / gn
        out[dt] = {'b': toward(b[1], vb), 'r': toward(r[1], vr), 'apart': apart, 'rs': math.hypot(*vr),
                   'bs': math.hypot(*vb)}
    return out


def contactReport(name, results):
    """How an engaged pair moves while the block is on (`inContact`)."""
    import statistics as st
    bl = [b for r in results for b in r.get('blocks', ()) if b.get('inContact')]
    print('== %s while the block is on (%d blocks)' % (name, len(bl)))
    for edge, lo, hi, line, label in ((True, 1.0, 99.0, True, 'edge 1+ yd outside his tackle, on a lineman'),
                                      (True, 1.0, 99.0, False, 'edge 1+ yd outside his tackle, on a back or tight end'),
                                      (True, -99.0, 1.0, None, 'edge within 1 yd of his tackle'),
                                      (False, -99.0, 99.0, None, 'inside')):
        g = [b['inContact'] for b in bl if b['edge'] == edge and lo <= (b.get('wide') if b.get('wide') is not None else 0.0) < hi
             and (line is None or bool(b.get('line')) == line)]
        if not g:
            continue
        print('  %s (%d)' % (label, len(g)))
        for dt in CONTACT_TIMES:
            v = [x[dt] for x in g if dt in x]
            if len(v) < 20:
                continue
            bs = sorted(x.get('bs', 0.0) for x in v)
            print('    +%.1f s n %5d  blocker toward the passer %+.2f yd/s, blocker speed %.2f (p90 %.2f) | rusher toward the passer %+.2f, rusher speed %.2f | apart %.2f' % (
                dt, len(v), st.median(x['b'] for x in v), st.median(x.get('bs', 0.0) for x in v), bs[min(len(bs) - 1, int(len(bs) * 0.9))],
                st.median(x['r'] for x in v), st.median(x['rs'] for x in v), st.median(x['apart'] for x in v)))
