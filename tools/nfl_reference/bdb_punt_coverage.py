"""NFL Big Data Bowl 2022: where the coverage is when a punt comes down.

Reference only -- licensed competition data, outside version control. For every punt in one tracking season, at the
frame it is received or fair-caught: the nearest kicking-team player to the returner, and the seconds from the kick.
At the frame an unfielded punt lands: the nearest kicking-team player to the ball. Streams the tracking file and keeps
only frames carrying those events. Usage: python tools/nfl_reference/bdb_punt_coverage.py [2018|2019|2020]"""
import csv, collections, math, os, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'
WANT = {'punt', 'punt_received', 'fair_catch', 'punt_land', 'punt_downed'}


def q(v):
    v = sorted(v)
    if not v:
        return '-'
    return '  '.join('p%d %.1f' % (p, v[min(len(v) - 1, int(p / 100 * len(v)))]) for p in (10, 25, 50, 75, 90))


def main(season='2018'):
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['specialTeamsPlayType'] == 'Punt'}
    frames = collections.defaultdict(lambda: collections.defaultdict(list))
    with open(os.path.join(D, 'tracking%s.csv' % season)) as fh:
        for r in csv.DictReader(fh):
            if r['event'] not in WANT:
                continue
            k = (r['gameId'], r['playId'])
            if k in plays:
                frames[k][(r['event'], int(r['frameId']))].append(r)
    atCatch, atFair, atLand, hangToCatch = [], [], [], []
    for k, evs in frames.items():
        play = plays[k]
        kicking = play['possessionTeam']
        kickFrame = min((f for (e, f) in evs if e == 'punt'), default=None)
        for (e, f), rows in evs.items():
            ball = next((r for r in rows if r['team'] == 'football'), None)
            if ball is None:
                continue
            bx, by = float(ball['x']), float(ball['y'])
            # the teams: the kicking team's abbreviation is in the plays table; tracking says home / away
            game = rows[0]['gameId']
            people = [r for r in rows if r['team'] != 'football']
            if e in ('punt_received', 'fair_catch'):
                ret = min(people, key=lambda r: math.hypot(float(r['x']) - bx, float(r['y']) - by))
                cover = [r for r in people if r['team'] != ret['team']]
                d = min(math.hypot(float(r['x']) - float(ret['x']), float(r['y']) - float(ret['y'])) for r in cover)
                (atCatch if e == 'punt_received' else atFair).append(d)
                if kickFrame is not None:
                    hangToCatch.append((f - kickFrame) / 10.0)
            elif e == 'punt_land':
                d = min(math.hypot(float(r['x']) - bx, float(r['y']) - by) for r in people)
                atLand.append(d)
    print('punts with tracking: %d' % len(frames))
    print('nearest coverage to the returner at a catch he returned  (n=%d): %s' % (len(atCatch), q(atCatch)))
    print('nearest coverage to the returner at a fair catch         (n=%d): %s' % (len(atFair), q(atFair)))
    print('nearest player to an unfielded punt as it lands          (n=%d): %s' % (len(atLand), q(atLand)))
    print('seconds from the kick to the catch                       (n=%d): %s' % (len(hangToCatch), q(hangToCatch)))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else '2018')
