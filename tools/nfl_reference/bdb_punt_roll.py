"""NFL Big Data Bowl 2022: how far an unfielded punt travels after it lands.

Reference only -- licensed competition data, outside version control. For every punt with a `punt_land` event: the
ball's position there, and where it is at the end of the play (downed, out of bounds, touchback or the last frame),
along the direction it was kicked. By PFF kick type (N spiral, A end-over-end). Usage:
python tools/nfl_reference/bdb_punt_roll.py [2018|2019|2020]"""
import csv, collections, os, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'
END = {'punt_downed', 'out_of_bounds', 'touchback', 'punt_received', 'fair_catch', 'punt_muffed'}


def main(season='2018'):
    pff = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'PFFScoutingData.csv')))}
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['specialTeamsPlayType'] == 'Punt'}
    land, end, last = {}, {}, {}
    with open(os.path.join(D, 'tracking%s.csv' % season)) as fh:
        for r in csv.DictReader(fh):
            if r['team'] != 'football':
                continue
            k = (r['gameId'], r['playId'])
            if k not in plays:
                continue
            f = int(r['frameId'])
            last[k] = (f, float(r['x']), r['playDirection'])
            if r['event'] == 'punt_land' and k not in land:
                land[k] = (f, float(r['x']))
            elif r['event'] in END and k in land and k not in end:
                end[k] = (r['event'], float(r['x']))
    by = collections.defaultdict(list)
    for k, (f, x) in land.items():
        ev, xe = end.get(k, ('last frame', last[k][1]))
        sign = 1.0 if last[k][2] == 'right' else -1.0
        roll = (xe - x) * sign
        by[(pff.get(k, {}).get('kickType', '?'))].append((roll, ev, plays[k]['specialTeamsResult']))
    for kt, v in by.items():
        rolls = sorted(r for r, *_ in v)
        n = len(rolls)
        if n < 10:
            continue
        print('%s  n=%d  roll after landing p10 %.1f p25 %.1f p50 %.1f p75 %.1f p90 %.1f   ended: %s' % (
            kt, n, rolls[n // 10], rolls[n // 4], rolls[n // 2], rolls[3 * n // 4], rolls[9 * n // 10],
            dict(collections.Counter(res for _r, _e, res in v).most_common(4))))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else '2018')
