"""NFL Big Data Bowl 2022: how wide a body is, from linemen standing shoulder to shoulder.

Reference only -- licensed competition data, outside version control. On a field goal or extra point the kicking team's
line sets with tight splits, most of it side by side on one depth. At the snap, for each pair of ADJACENT linemen (the
seven nearest the ball, ordered across the field), the distance between their tracking chips (in the shoulder pads):
the tightest of these is two men whose shoulders are touching, which bounds the width of a body. Usage:
python tools/nfl_reference/bdb_shoulders.py [2018]"""
import csv, collections, math, os, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'


def main(season='2018'):
    games = {r['gameId']: r for r in csv.DictReader(open(os.path.join(D, 'games.csv')))}
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['specialTeamsPlayType'] in ('Field Goal', 'Extra Point')}
    snap = collections.defaultdict(list)
    with open(os.path.join(D, 'tracking%s.csv' % season)) as fh:
        for r in csv.DictReader(fh):
            if r['event'] == 'ball_snap' and (r['gameId'], r['playId']) in plays:
                snap[(r['gameId'], r['playId'])].append(r)
    gaps, sideGaps, depthDiff, tightest = [], [], [], []
    for k, rows in snap.items():
        g = games.get(k[0])
        ball = next((r for r in rows if r['team'] == 'football'), None)
        if g is None or ball is None:
            continue
        kick = 'home' if g['homeTeamAbbr'] == plays[k]['possessionTeam'] else 'away'
        bx, by = float(ball['x']), float(ball['y'])
        line = sorted((r for r in rows if r['team'] == kick),
                      key=lambda r: math.hypot(float(r['x']) - bx, float(r['y']) - by))[:7]
        line.sort(key=lambda r: float(r['y']))
        per = []
        for a, b in zip(line, line[1:]):
            dx, dy = float(b['x']) - float(a['x']), float(b['y']) - float(a['y'])
            d = math.hypot(dx, dy)
            gaps.append(d)
            sideGaps.append(abs(dy))
            depthDiff.append(abs(dx))
            per.append(d)
        if per:
            tightest.append(min(per))

    def q(v):
        v = sorted(v)
        return '  '.join('p%d %.2f' % (p, v[min(len(v) - 1, int(p / 100 * len(v)))]) for p in (1, 5, 10, 25, 50, 75))

    print('adjacent linemen at the snap, chip to chip (yd): %s  (n=%d)' % (q(gaps), len(gaps)))
    print('  ...across the field: %s' % q(sideGaps))
    print('  ...in depth:         %s' % q(depthDiff))
    print('tightest pair on each snap: %s  (n=%d)' % (q(tightest), len(tightest)))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else '2018')
