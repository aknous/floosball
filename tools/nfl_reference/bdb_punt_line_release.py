"""NFL Big Data Bowl 2022: when the punt team's line leaves, by how many rush.

Reference only -- licensed competition data, outside version control. The punt team's five men nearest the ball at the
snap (the snapper, guards and tackles), and how far past the line of scrimmage each is at 0.5 / 1.0 / 1.5 / 2.0 s after
the snap, by how many rushed (PFF). Positive is downfield. Usage: python tools/nfl_reference/bdb_punt_line_release.py
[2018|2019|2020]"""
import csv, collections, math, os, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'
AT = (0.5, 1.0, 1.5, 2.0)


def n(cell):
    return len([x for x in (cell or '').split(';') if x.strip() and x.strip() != 'NA'])


def main(season='2018'):
    games = {r['gameId']: r for r in csv.DictReader(open(os.path.join(D, 'games.csv')))}
    pff = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'PFFScoutingData.csv')))}
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['specialTeamsPlayType'] == 'Punt'}
    frames = collections.defaultdict(list)
    with open(os.path.join(D, 'tracking%s.csv' % season)) as fh:
        for r in csv.DictReader(fh):
            k = (r['gameId'], r['playId'])
            if k in plays:
                frames[k].append(r)
    out = collections.defaultdict(lambda: collections.defaultdict(list))
    for k, rows in frames.items():
        g = games.get(k[0])
        snapF = next((int(r['frameId']) for r in rows if r['event'] == 'ball_snap'), None)
        if g is None or snapF is None:
            continue
        kick = 'home' if g['homeTeamAbbr'] == plays[k]['possessionTeam'] else 'away'
        sign = 1.0 if rows[0]['playDirection'] == 'right' else -1.0
        at0 = [r for r in rows if int(r['frameId']) == snapF]
        ball = next((r for r in at0 if r['team'] == 'football'), None)
        if ball is None:
            continue
        bx, by = float(ball['x']), float(ball['y'])
        mine = sorted((r for r in at0 if r['team'] == kick),
                      key=lambda r: math.hypot(float(r['x']) - bx, float(r['y']) - by))[:5]
        ids = {r['nflId'] for r in mine}
        rush = n(pff.get(k, {}).get('puntRushers'))
        bucket = '0' if rush == 0 else '1-2' if rush <= 2 else '3-5' if rush <= 5 else '6+'
        byFrame = collections.defaultdict(dict)
        for r in rows:
            if r['nflId'] in ids:
                byFrame[int(r['frameId'])][r['nflId']] = (float(r['x']) - bx) * sign
        for t in AT:
            f = snapF + int(round(t * 10))
            if len(byFrame.get(f, {})) == 5:
                out[bucket][t].extend(byFrame[f].values())
    for b in ('0', '1-2', '3-5', '6+'):
        if b in out:
            print('rush %-4s line past the LOS: ' % b + '  '.join(
                '%.1fs p50 %4.1f (p75 %4.1f)' % (t, st.median(out[b][t]), sorted(out[b][t])[3 * len(out[b][t]) // 4])
                for t in AT if out[b][t]))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else '2018')
