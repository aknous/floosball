"""NFL Big Data Bowl 2021: interception returns.

Reference only -- licensed competition data, outside version control. Every play with an `interception` event:
the interceptor is the defender nearest the ball at that frame; the return is his travel toward the passing team's
goal from there to the end of the play (tackle / out of bounds / touchdown), and how it ended. Compare with the sim's
`turnoverReturn` (initiative.runItBack). Usage: python tools/nfl_reference/bdb_int_return.py [weeks]"""
import csv, collections, glob, math, os, re, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
ENDS = ('tackle', 'out_of_bounds', 'touchdown', 'fumble')


def measure(weekCount):
    picks = {(r['gameId'], r['playId']) for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))) if r['passResult'] == 'IN'}
    frames = collections.defaultdict(lambda: collections.defaultdict(list))
    weeks = sorted(glob.glob(os.path.join(D, 'week*.csv')), key=lambda p: int(re.findall(r'\d+', os.path.basename(p))[0]))
    for w in weeks[:weekCount]:
        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            if k in picks:
                frames[k][int(r['frameId'])].append(r)
    rows = []
    for k, fr in frames.items():
        ids = sorted(fr)
        ev = {i: next((r['event'] for r in fr[i] if r['event'] not in ('None', '')), None) for i in ids}
        picked = next((i for i in ids if ev[i] == 'pass_outcome_interception'), None)
        if picked is None:
            continue
        end = next((i for i in ids if i > picked and ev[i] in ENDS), ids[-1])
        ball = next((r for r in fr[picked] if r['team'] == 'football'), None)
        qbTeam = {r['team'] for r in fr[ids[0]] if r['position'] == 'QB'}
        if ball is None or not qbTeam:
            continue
        dfn = [r for r in fr[picked] if r['team'] not in qbTeam and r['team'] != 'football']
        if not dfn:
            continue
        who = min(dfn, key=lambda r: math.hypot(float(r['x']) - float(ball['x']), float(r['y']) - float(ball['y'])))['nflId']
        at = lambda i: next((r for r in fr[i] if r['nflId'] == who), None)
        a0, a1 = at(picked), at(end)
        if a0 is None or a1 is None:
            continue
        sign = -1.0 if fr[picked][0]['playDirection'] == 'right' else 1.0     # toward the passing team's goal
        endZone = (float(a0['x']) > 110 or float(a0['x']) < 10)
        rows.append({'yards': sign * (float(a1['x']) - float(a0['x'])), 'how': ev[end] or 'end of tracking',
                     'secs': (end - picked) / 10.0, 'endZone': endZone, 'pos': a0['position'],
                     'speed': float(a0['s'])})
    return rows


def report(label, rows):
    y = [r['yards'] for r in rows]
    q = st.quantiles(y, n=10)
    print('%s: %d interceptions' % (label, len(rows)))
    print('  return yards mean %.1f  p10 %.1f  p25 %.1f  p50 %.1f  p75 %.1f  p90 %.1f  max %.1f' % (
        st.mean(y), q[0], q[2], q[4], q[6], q[8], max(y)))
    print('  ended: %s' % dict(collections.Counter(r['how'] for r in rows).most_common()))
    print('  caught in the end zone %.0f%%;  returned 20+ %.0f%%;  0 or less %.0f%%;  seconds p50 %.1f' % (
        100 * sum(r['endZone'] for r in rows) / len(rows), 100 * sum(v >= 20 for v in y) / len(y),
        100 * sum(v <= 0 for v in y) / len(y), st.median(r['secs'] for r in rows)))
    print('  interceptor speed at the catch p50 %.1f yd/s' % st.median(r['speed'] for r in rows))


if __name__ == '__main__':
    report('NFL', measure(int(sys.argv[1]) if len(sys.argv) > 1 else 17))
