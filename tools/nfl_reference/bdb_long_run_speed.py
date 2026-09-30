"""NFL: does a ball carrier hold top speed on a long run, or burst and fade?

Reference only -- licensed competition data outside version control. Two samples:
- BDB 2022 (2018 season): punt/kick returns of 30+ yards, the returner's speed from the catch;
- BDB 2021 (2018 passing, weeks 1-4): catches with 20+ yards after the catch, the receiver from the catch.
Speed is read every 0.5 s from the start of the carry to the end of the play, as a median across plays, and
also as a share of that carrier's own peak on the play (so a slow and a fast man both read 100% at the top).
Usage: python tools/nfl_reference/bdb_long_run_speed.py"""
import csv, collections, glob, os, re, statistics as st

STEPS = [0.5 * i for i in range(0, 17)]


def profile(label, runs):
    """runs: list of [(t, speed)] from the start of the carry to the whistle."""
    print('%s: %d plays' % (label, len(runs)))
    for t in STEPS:
        at = []
        rel = []
        for r in runs:
            peak = max(s for _t, s in r)
            pts = [s for tt, s in r if abs(tt - t) < 0.051]
            if pts and peak > 0.5:
                at.append(pts[0]); rel.append(pts[0] / peak)
        if len(at) >= 15:
            print('  t %4.1fs  n=%4d  speed p50 %.2f  share of his peak p50 %3.0f%%' % (t, len(at), st.median(at), 100 * st.median(rel)))
    # where the peak falls, and how far below it the carrier is at the end
    tp = [max(r, key=lambda x: x[1])[0] for r in runs]
    endShare = [r[-1][1] / max(s for _t, s in r) for r in runs if max(s for _t, s in r) > 0.5]
    print('  peak reached at t p50 %.1fs;  speed in the last frame %.0f%% of peak (p50)' % (st.median(tp), 100 * st.median(endShare)))


# returns
D2 = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'
ret = {}
for r in csv.DictReader(open(os.path.join(D2, 'plays.csv'))):
    y = r['kickReturnYardage']
    if r['specialTeamsResult'] == 'Return' and y not in ('NA', '') and float(y) >= 30 and r['returnerId'] not in ('NA', ''):
        ret[(r['gameId'], r['playId'])] = r['returnerId'].split(';')[0].split('.')[0]
fr = collections.defaultdict(dict)
evs = collections.defaultdict(dict)
for r in csv.DictReader(open(os.path.join(D2, 'tracking2018.csv'))):
    k = (r['gameId'], r['playId'])
    if k in ret:
        f = int(r['frameId'])
        if r['event'] not in ('None', '', 'NA'):
            evs[k][f] = r['event']
        if r['nflId'] == ret[k]:
            fr[k][f] = float(r['s'])
runs = []
for k, sp in fr.items():
    start = next((f for f in sorted(evs[k]) if evs[k][f] in ('punt_received', 'kick_received')), None)
    end = next((f for f in sorted(evs[k]) if start and f > start and evs[k][f] in ('tackle', 'out_of_bounds', 'touchdown')), None)
    if start is None or end is None:
        continue
    runs.append([((f - start) / 10.0, sp[f]) for f in sorted(sp) if start <= f <= end])
profile('NFL returns of 30+ yards (from the catch)', runs)

# catch-and-run
D1 = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
cat = {}
for r in csv.DictReader(open(os.path.join(D1, 'plays.csv'))):
    if r['passResult'] == 'C':
        cat[(r['gameId'], r['playId'])] = r
weeks = sorted(glob.glob(os.path.join(D1, 'week*.csv')), key=lambda p: int(re.findall(r'\d+', os.path.basename(p))[0]))[:4]
frames = collections.defaultdict(lambda: collections.defaultdict(list))
for w in weeks:
    for r in csv.DictReader(open(w)):
        k = (r['gameId'], r['playId'])
        if k in cat:
            frames[k][int(r['frameId'])].append(r)
runs = []
for k, f in frames.items():
    ids = sorted(f)
    ev = {i: next((r['event'] for r in f[i] if r['event'] not in ('None', '')), None) for i in ids}
    caught = next((i for i in ids if ev[i] == 'pass_outcome_caught'), None)
    end = next((i for i in ids if caught and i > caught and ev[i] in ('tackle', 'out_of_bounds', 'touchdown')), None)
    if caught is None or end is None:
        continue
    ball = next((r for r in f[caught] if r['team'] == 'football'), None)
    qb = {r['team'] for r in f[ids[0]] if r['position'] == 'QB'}
    if ball is None or not qb:
        continue
    bx = float(ball['x'])
    off = [r for r in f[caught] if r['team'] in qb]
    if not off:
        continue
    car = min(off, key=lambda r: abs(float(r['x']) - bx) + abs(float(r['y']) - float(ball['y'])))['nflId']
    xs = {i: next((float(r['x']) for r in f[i] if r['nflId'] == car), None) for i in (caught, end)}
    if None in xs.values() or abs(xs[end] - xs[caught]) < 20:
        continue
    runs.append([((i - caught) / 10.0, next(float(r['s']) for r in f[i] if r['nflId'] == car))
                 for i in ids if caught <= i <= end and any(r['nflId'] == car for r in f[i])])
profile('NFL catches with 20+ yards after the catch', runs)
