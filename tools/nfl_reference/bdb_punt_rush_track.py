"""NFL Big Data Bowl 2022: how close the rush gets to the punter.

Reference only -- licensed competition data, outside version control. At the frame the ball is kicked (`punt`, or
`punt_blocked`): the nearest receiving-team player to the punter, by how many rushed (PFF), and on blocked punts.
Usage: python tools/nfl_reference/bdb_punt_rush_track.py [2018|2019|2020]"""
import csv, collections, math, os, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'


def q(v):
    v = sorted(v)
    if not v:
        return '-'
    return '  '.join('p%d %.1f' % (p, v[min(len(v) - 1, int(p / 100 * len(v)))]) for p in (10, 25, 50, 75, 90)) \
        + '  (n=%d)' % len(v)


def main(season='2018'):
    games = {r['gameId']: r for r in csv.DictReader(open(os.path.join(D, 'games.csv')))}
    pff = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'PFFScoutingData.csv')))}
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['specialTeamsPlayType'] == 'Punt'}
    at = collections.defaultdict(list)
    with open(os.path.join(D, 'tracking%s.csv' % season)) as fh:
        for r in csv.DictReader(fh):
            if r['event'] not in ('punt', 'punt_blocked'):
                continue
            k = (r['gameId'], r['playId'])
            if k in plays:
                at[k].append(r)
    by = collections.defaultdict(list)
    for k, rows in at.items():
        p = plays[k]
        kicker = next((r for r in rows if r['nflId'] == p['kickerId']), None)
        if kicker is None or k[0] not in games:
            continue
        g = games[k[0]]
        kickTeam = 'home' if g['homeTeamAbbr'] == p['possessionTeam'] else 'away'
        others = [r for r in rows if r['team'] not in ('football', kickTeam)]
        if not others:
            continue
        d = min(math.hypot(float(r['x']) - float(kicker['x']), float(r['y']) - float(kicker['y'])) for r in others)
        n = len([x for x in (pff.get(k, {}).get('puntRushers') or '').split(';') if x.strip() and x.strip() != 'NA'])
        by['blocked' if p['specialTeamsResult'] == 'Blocked Punt' else min(n, 4)].append(d)
    print('nearest receiving-team man to the punter as he kicks it (yards):')
    for key in sorted(by, key=str):
        print('  %-8s %s' % ('%s rushers' % key if key != 'blocked' else 'blocked', q(by[key])))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else '2018')
