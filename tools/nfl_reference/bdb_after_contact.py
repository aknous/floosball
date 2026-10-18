"""NFL Big Data Bowl 2021: how far a receiver goes after a defender first gets to him.

Reference only -- licensed competition data, outside version control. Caught passes that end in a tackle.
FIRST CONTACT is measured, not read off the label: the first frame after the catch at which any defender is
within CONTACT_YARDS of the carrier (centre to centre), so the sim can be measured the same way
(`sim_after_contact.py`). From there to the tackle: yards gained along the offense's direction, seconds, and
how many different defenders got within CONTACT_YARDS of him (a proxy for tacklers he went through).
Usage: python tools/nfl_reference/bdb_after_contact.py [weeks]"""
import csv, collections, glob, math, os, re, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
CONTACT_YARDS = 1.0


def report(label, rows):
    y = [r['yards'] for r in rows]
    q = st.quantiles(y, n=10)
    print('%s: %d tackled catches' % (label, len(rows)))
    b = [r['before'] for r in rows]
    qb = st.quantiles(b, n=10)
    print('  yards catch -> first contact: mean %.2f  p50 %.1f  p75 %.1f  p90 %.1f  share 3+ %.0f%%  5+ %.0f%%' % (
        st.mean(b), qb[4], qb[6], qb[8], 100 * sum(v >= 3 for v in b) / len(b), 100 * sum(v >= 5 for v in b) / len(b)))
    print('  yards after first contact: mean %.2f  p10 %.1f  p25 %.1f  p50 %.1f  p75 %.1f  p90 %.1f' % (
        st.mean(y), q[0], q[1], q[4], q[6], q[8]))
    print('  share 3+ %.0f%%  5+ %.0f%%  10+ %.0f%%' % tuple(100 * sum(v >= t for v in y) / len(y) for t in (3, 5, 10)))
    print('  seconds after first contact p50 %.1f  p90 %.1f' % (st.median(r['secs'] for r in rows),
                                                              st.quantiles([r['secs'] for r in rows], n=10)[8]))
    sp = [r for r in rows if r.get('s0') is not None and r.get('s5') is not None]
    if sp:
        print('  carrier speed at first contact p50 %.1f yd/s, 0.5 s later %.1f (or at the whistle if sooner)' % (
            st.median(r['s0'] for r in sp), st.median(r['s5'] for r in sp)))
    print('  defenders within a yard of him: %s' % dict(sorted(collections.Counter(min(r['touched'], 4) for r in rows).items())))
    for side in ('front', 'side', 'behind'):
        v = [r['yards'] for r in rows if r.get('from') == side]
        if len(v) > 9:
            print('  first man from %-6s %3.0f%%  yards after: mean %.2f  p25 %.1f  p50 %.1f  p75 %.1f' % (
                side, 100 * len(v) / len(rows), st.mean(v), *[st.quantiles(v, n=4)[j] for j in range(3)]))


def fromWhere(cx, cy, cvx, cvy, dx, dy):
    """Bearing of the first man from the carrier's heading: front (< 60 deg), side, behind (> 120 deg)."""
    s = math.hypot(cvx, cvy); d = math.hypot(dx - cx, dy - cy)
    if s < 0.5 or d < 1e-6:
        return 'side'
    b = math.degrees(math.acos(max(-1.0, min(1.0, ((dx - cx) * cvx + (dy - cy) * cvy) / (s * d)))))
    return 'front' if b < 60 else ('behind' if b > 120 else 'side')


def measure(weekCount):
    cat = {(r['gameId'], r['playId']) for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))) if r['passResult'] == 'C'}
    frames = collections.defaultdict(lambda: collections.defaultdict(list))
    weeks = sorted(glob.glob(os.path.join(D, 'week*.csv')), key=lambda p: int(re.findall(r'\d+', os.path.basename(p))[0]))
    for w in weeks[:weekCount]:
        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            if k in cat:
                frames[k][int(r['frameId'])].append(r)
    rows = []
    for k, fr in frames.items():
        ids = sorted(fr)
        ev = {i: next((r['event'] for r in fr[i] if r['event'] not in ('None', '')), None) for i in ids}
        caught = next((i for i in ids if ev[i] == 'pass_outcome_caught'), None)
        end = next((i for i in ids if caught and i > caught and ev[i] in ('tackle', 'out_of_bounds', 'touchdown')), None)
        if caught is None or end is None or ev[end] != 'tackle':
            continue
        ball = next((r for r in fr[caught] if r['team'] == 'football'), None)
        qbTeam = {r['team'] for r in fr[ids[0]] if r['position'] == 'QB'}
        if ball is None or not qbTeam:
            continue
        off = [r for r in fr[caught] if r['team'] in qbTeam]
        car = min(off, key=lambda r: math.hypot(float(r['x']) - float(ball['x']), float(r['y']) - float(ball['y'])))['nflId']
        sign = 1.0 if fr[caught][0]['playDirection'] == 'right' else -1.0
        who = lambda i: next((r for r in fr[i] if r['nflId'] == car), None)
        first, touched, frm = None, set(), None
        for i in range(caught, end + 1):
            c = who(i)
            if c is None:
                continue
            cx, cy = float(c['x']), float(c['y'])
            for r in fr[i]:
                if r['team'] in qbTeam or r['team'] == 'football':
                    continue
                if math.hypot(float(r['x']) - cx, float(r['y']) - cy) <= CONTACT_YARDS:
                    touched.add(r['nflId'])
                    if first is None:
                        first = i
                        th = math.radians(float(c['dir'])) if c['dir'] not in ('NA', '') else 0.0
                        frm = fromWhere(cx, cy, float(c['s']) * math.sin(th), float(c['s']) * math.cos(th),
                                        float(r['x']), float(r['y']))
        if first is None or who(first) is None or who(end) is None or who(caught) is None:
            continue
        rows.append({'yards': sign * (float(who(end)['x']) - float(who(first)['x'])), 'secs': (end - first) / 10.0,
                     'before': sign * (float(who(first)['x']) - float(who(caught)['x'])), 'touched': len(touched),
                     'from': frm, 's0': float(who(first)['s']),
                     's5': float(who(min(first + 5, end))['s']) if who(min(first + 5, end)) is not None else None})
    return rows


if __name__ == '__main__':
    report('NFL', measure(int(sys.argv[1]) if len(sys.argv) > 1 else 4))
