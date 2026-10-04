"""NFL Big Data Bowl 2019 (2017 weeks 1-6, every play tracked): how an outside run develops, against the inside runs.

Reference only -- licensed competition data, kept outside version control (main checkout data/datasets). Designed runs
by a non-quarterback, by the gap the play-by-play names ('left end', 'right tackle', 'up the middle'). For each run,
from the handoff to the end of the play (tackle / out of bounds / touchdown):
  * how far sideways the carrier went toward the side he ran to, and where his widest point was (yards past the line);
  * how far from his own sideline he finished, and whether he went out of bounds;
  * at his widest point, the defenders within 8 yards in front of him: how many outside him, how many inside him.
Normalised so the offense attacks +x and 'out' is the side the run went to.
Usage: python tools/nfl_reference/bdb2019_end_runs.py [games]"""
import collections, csv, glob, math, os, re, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2019'
GAP = re.compile(r'\b(left|right) (end|tackle|guard)\b|\bup the middle\b')
WIDTH = 53.33


def plays():
    games = {r['gameId']: r for r in csv.DictReader(open(os.path.join(D, 'games.csv')))}
    out = {}
    for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
        d = r['playDescription']
        if r['isSTPlay'] == 'TRUE' or r['PassResult'] not in ('', 'NA') or 'scrambles' in d or 'kneels' in d:
            continue
        if 'Aborted' in d or 'FUMBLES' in d or 'Direct snap' in d or r['isPenalty'] == 'TRUE':
            continue
        m = GAP.search(d)
        if not m:
            continue
        gap = 'middle' if m.group(0) == 'up the middle' else m.group(2)
        g = games.get(r['gameId'])
        if g is None:
            continue
        side = 'home' if r['possessionTeam'] == g['homeTeamAbbr'] else 'away'
        out[(r['gameId'], r['playId'])] = {'gap': gap, 'dir': m.group(1) if m.group(1) else None, 'side': side,
                                           'yards': float(r['PlayResult']), 'oob': ' ob ' in d + ' ',
                                           'desc': d, 'form': r['offenseFormation']}
    return out


def track(path, wanted):
    frames = collections.defaultdict(lambda: collections.defaultdict(dict))
    with open(path) as fh:
        for r in csv.DictReader(fh):
            k = (r['gameId'], r['playId'])
            if k not in wanted or r['x'] == 'NA' or r['y'] == 'NA':
                continue
            frames[k][int(r['frame.id'])][r['nflId'] if r['team'] != 'ball' else 'ball'] = (
                float(r['x']), float(r['y']), r['team'], r['event'])
    return frames


def measure(p, fr):
    ids = sorted(fr)
    ev = {}
    for f in ids:
        for v in fr[f].values():
            if v[3] not in ('NA', ''):
                ev.setdefault(v[3], f)
    snap, hand = ev.get('ball_snap'), ev.get('handoff')
    if snap is None or hand is None:
        return None
    end = min((ev[e] for e in ('tackle', 'out_of_bounds', 'touchdown') if e in ev), default=ids[-1])
    ball = fr[snap].get('ball')
    if ball is None:
        return None
    off = [v for k, v in fr[snap].items() if k != 'ball' and v[2] == p['side']]
    dfn = [v for k, v in fr[snap].items() if k != 'ball' and v[2] != p['side']]
    sx = 1.0 if st.mean(v[0] for v in off) < ball[0] else -1.0          # the offense attacks +x
    los = ball[0]
    # the carrier: the offensive player nearest the ball a few frames after the handoff
    f2 = min(ids, key=lambda f: abs(f - (hand + 3)))
    b2 = fr[f2].get('ball')
    if b2 is None:
        return None
    car = min((k for k, v in fr[f2].items() if k != 'ball' and v[2] == p['side']),
              key=lambda k: math.hypot(fr[f2][k][0] - b2[0], fr[f2][k][1] - b2[1]))
    path = [(f, fr[f][car]) for f in ids if hand <= f <= end and car in fr[f]]
    if len(path) < 3:
        return None
    y0 = path[0][1][1]
    yl = path[-1][1][1]
    out = 1.0 if yl >= y0 else -1.0                                   # the side he went to
    k = max(range(len(path)), key=lambda j: out * (path[j][1][1] - y0))
    fw, (wx, wy, _t, _e) = path[k]
    wide = out * (wy - y0)
    depth = sx * (wx - los)
    toLine = (WIDTH - yl) if out > 0 else yl
    outside = inside = 0
    for kk, v in fr[fw].items():
        if kk == 'ball' or v[2] == p['side']:
            continue
        ahead = sx * (v[0] - wx)
        if 0.0 < ahead < 8.0:
            if out * (v[1] - wy) > 0.0:
                outside += 1
            elif abs(v[1] - wy) < 8.0:
                inside += 1
    oob = p['oob'] or ('out_of_bounds' in ev and ev['out_of_bounds'] <= end + 1)
    return dict(gap=p['gap'], yards=p['yards'], wide=wide, depth=depth, toLine=toLine, oob=oob,
                outside=outside, inside=inside, startLine=(WIDTH - y0) if out > 0 else y0)


def main(nGames=999):
    ps = plays()
    rows = []
    for path in sorted(glob.glob(os.path.join(D, 'tracking_gameId_*.csv')))[:nGames]:
        gid = os.path.basename(path)[16:26]
        wanted = {k for k in ps if k[0] == gid}
        if not wanted:
            continue
        for k, fr in track(path, wanted).items():
            m = measure(ps[k], fr)
            if m is not None:
                rows.append(m)
    q = lambda v, p: sorted(v)[min(len(v) - 1, int(p * len(v)))]
    for gap in ('middle', 'guard', 'tackle', 'end'):
        g = [r for r in rows if r['gap'] == gap]
        if not g:
            continue
        n = len(g)
        print('%-7s %4d  ypc %.2f  out of bounds %4.1f%%  | sideways p50 %.1f p75 %.1f p90 %.1f  | widest at depth p50 %.1f'
              '  | finished from sideline p10 %.1f p25 %.1f p50 %.1f' % (
                  gap, n, st.mean(r['yards'] for r in g), 100.0 * sum(r['oob'] for r in g) / n,
                  q([r['wide'] for r in g], .5), q([r['wide'] for r in g], .75), q([r['wide'] for r in g], .9),
                  q([r['depth'] for r in g], .5), q([r['toLine'] for r in g], .1), q([r['toLine'] for r in g], .25),
                  q([r['toLine'] for r in g], .5)))
    end = [r for r in rows if r['gap'] == 'end']
    if end:
        print('end runs, at his widest: a defender outside him in front %.0f%% (median outside %d, inside %d)' % (
            100.0 * sum(r['outside'] > 0 for r in end) / len(end), q([r['outside'] for r in end], .5),
            q([r['inside'] for r in end], .5)))
        for lab, b in (('out of bounds', [r for r in end if r['oob']]), ('in bounds', [r for r in end if not r['oob']])):
            if b:
                print('   %-14s %3d  yards p50 %.1f  sideways p50 %.1f  started from his sideline p50 %.1f  finished p50 %.1f' % (
                    lab, len(b), q([r['yards'] for r in b], .5), q([r['wide'] for r in b], .5),
                    q([r['startLine'] for r in b], .5), q([r['toLine'] for r in b], .5)))
        for lo, hi in ((-99, 0), (1, 3), (4, 6), (7, 9), (10, 99)):
            b = [r for r in end if lo <= r['yards'] <= hi]
            if b:
                print('   gain %3d..%-3d %3d  out %4.1f%%  sideways p50 %.1f  finished from sideline p50 %.1f' % (
                    lo, hi, len(b), 100.0 * sum(r['oob'] for r in b) / len(b), q([r['wide'] for r in b], .5),
                    q([r['toLine'] for r in b], .5)))


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 999)
