"""NFL Big Data Bowl 2021: fumbles on pass plays (catches and sacks).

Reference only -- licensed competition data, outside version control. Every play with a `fumble` event: whether it
came after a catch or on a sack, how far the loose ball went and for how long before a recovery event, who
recovered, how many players were within 3 yards of the ball when it came out, and how far the recoverer moved the
ball after (toward the end his team attacks). Plus the rates: fumbles per completion and per sack.
Usage: python tools/nfl_reference/bdb_fumble.py [weeks]"""
import csv, collections, glob, math, os, re, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
ENDS = ('tackle', 'out_of_bounds', 'touchdown')


def measure(weekCount):
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))}
    frames = collections.defaultdict(lambda: collections.defaultdict(list))
    evs = collections.defaultdict(set)
    weeks = sorted(glob.glob(os.path.join(D, 'week*.csv')), key=lambda p: int(re.findall(r'\d+', os.path.basename(p))[0]))
    games = set()
    for w in weeks[:weekCount]:
        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            games.add(r['gameId'])
            if r['event'] not in ('None', ''):
                evs[k].add(r['event'])
    # second pass for the frames before the fumble of plays that had one
    fumbled = {k for k, e in evs.items() if 'fumble' in e}
    frames = collections.defaultdict(lambda: collections.defaultdict(list))
    for w in weeks[:weekCount]:
        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            if k in fumbled:
                frames[k][int(r['frameId'])].append(r)
    inGames = {k for k in plays if k[0] in games}
    comps = sum(plays[k]['passResult'] == 'C' for k in inGames)
    sacks = sum(plays[k]['passResult'] == 'S' for k in inGames)
    rows = []
    for k in fumbled:
        fr = frames[k]
        ids = sorted(fr)
        ev = {i: next((r['event'] for r in fr[i] if r['event'] not in ('None', '')), None) for i in ids}
        f0 = next((i for i in ids if ev[i] == 'fumble'), None)
        if f0 is None:
            continue
        rec = next((i for i in ids if i > f0 and ev[i] in ('fumble_offense_recovered', 'fumble_defense_recovered')), None)
        ball = lambda i: next((r for r in fr[i] if r['team'] == 'football'), None)
        b0 = ball(f0)
        qbTeam = {r['team'] for r in fr[ids[0]] if r['position'] == 'QB'}
        kind = {'C': 'after catch', 'S': 'sack'}.get(plays[k]['passResult'], 'other')
        row = {'kind': kind, 'recovered': None if rec is None else ('defense' if 'defense' in ev[rec] else 'offense')}
        if b0 is not None:
            near = [r for r in fr[f0] if r['team'] != 'football' and
                    math.hypot(float(r['x']) - float(b0['x']), float(r['y']) - float(b0['y'])) <= 3.0]
            row['near'] = len(near)
            row['nearDefense'] = sum(r['team'] not in qbTeam for r in near)
        if rec is not None and b0 is not None and ball(rec) is not None:
            b1 = ball(rec)
            row['travel'] = math.hypot(float(b1['x']) - float(b0['x']), float(b1['y']) - float(b0['y']))
            row['secs'] = (rec - f0) / 10.0
            sign = 1.0 if fr[ids[0]][0]['playDirection'] == 'right' else -1.0
            if row['recovered'] == 'defense':
                sign = -sign
            end = next((i for i in ids if i > rec and ev[i] in ENDS), None)
            if end is not None and ball(end) is not None:
                row['advance'] = sign * (float(ball(end)['x']) - float(b1['x']))
        rows.append(row)
    return rows, comps, sacks


def report(rows, comps, sacks):
    print('NFL pass-play fumbles: %d  (completions %d, sacks %d)' % (len(rows), comps, sacks))
    for kind, base in (('after catch', comps), ('sack', sacks)):
        v = [r for r in rows if r['kind'] == kind]
        if v:
            print('  %-11s %3d = %.2f%% of %s;  defense recovered %.0f%% of those with a recovery event' % (
                kind, len(v), 100 * len(v) / max(1, base), 'completions' if kind == 'after catch' else 'sacks',
                100 * sum(r['recovered'] == 'defense' for r in v) / max(1, sum(r['recovered'] is not None for r in v))))
    rec = [r for r in rows if 'travel' in r]
    if len(rec) > 3:
        print('  loose ball: travel p25/p50/p75 %.1f / %.1f / %.1f yds, secs p50 %.1f' % (
            *st.quantiles([r['travel'] for r in rec], n=4), st.median(r['secs'] for r in rec)))
    near = [r for r in rows if 'near' in r]
    if near:
        print('  players within 3 yds of the ball as it came out: p50 %.0f (defenders %.0f)' % (
            st.median(r['near'] for r in near), st.median(r['nearDefense'] for r in near)))
    adv = [r['advance'] for r in rows if 'advance' in r]
    if adv:
        print('  recoverer advanced it: p50 %.1f yds, 0 or less %.0f%%, 10+ %.0f%%  (n=%d)' % (
            st.median(adv), 100 * sum(a <= 0.5 for a in adv) / len(adv), 100 * sum(a >= 10 for a in adv) / len(adv), len(adv)))
    print('  no recovery event on %d' % sum(r['recovered'] is None for r in rows))


if __name__ == '__main__':
    report(*measure(int(sys.argv[1]) if len(sys.argv) > 1 else 17))
