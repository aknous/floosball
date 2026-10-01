"""NFL Big Data Bowl 2022: where the punt team lines up at the snap.

Reference only -- licensed competition data, outside version control. At the `ball_snap` frame of every punt, each
kicking-team player's depth behind the line of scrimmage and his width from the ball, sorted by depth. Usage:
python tools/nfl_reference/bdb_punt_formation.py [2018|2019|2020]"""
import csv, collections, os, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'


def main(season='2018'):
    games = {r['gameId']: r for r in csv.DictReader(open(os.path.join(D, 'games.csv')))}
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['specialTeamsPlayType'] == 'Punt'}
    snap = collections.defaultdict(list)
    with open(os.path.join(D, 'tracking%s.csv' % season)) as fh:
        for r in csv.DictReader(fh):
            if r['event'] != 'ball_snap':
                continue
            k = (r['gameId'], r['playId'])
            if k in plays:
                snap[k].append(r)
    by = collections.defaultdict(list)
    for k, rows in snap.items():
        g = games.get(k[0])
        ball = next((r for r in rows if r['team'] == 'football'), None)
        if g is None or ball is None:
            continue
        kick = 'home' if g['homeTeamAbbr'] == plays[k]['possessionTeam'] else 'away'
        sign = 1.0 if rows[0]['playDirection'] == 'right' else -1.0
        bx, by_ = float(ball['x']), float(ball['y'])
        men = sorted(((bx - float(r['x'])) * sign, abs(float(r['y']) - by_)) for r in rows if r['team'] == kick)
        if len(men) != 11:
            continue
        for i, (depth, width) in enumerate(men):
            by[i].append((depth, width))
    print('punt team at the snap, by depth rank (0 = nearest the line):')
    for i in sorted(by):
        v = by[i]
        print('  #%2d  depth p50 %5.1f (p10 %5.1f p90 %5.1f)   width p50 %5.1f' % (
            i, st.median(d for d, w in v), sorted(d for d, w in v)[len(v) // 10],
            sorted(d for d, w in v)[9 * len(v) // 10], st.median(w for d, w in v)))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else '2018')
