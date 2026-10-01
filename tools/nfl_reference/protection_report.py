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
