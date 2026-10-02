"""NFL Big Data Bowl 2022: the onside kick's ball -- how it leaves the tee and how it travels. 2018-20.

Reference only -- licensed competition data, outside version control. In the kicking team's frame (+x downfield, +y
toward the side it is kicked to): the ball's ground speed over the first 0.3 s, its heading off straight downfield, and
its ground distance from the tee at each 0.2 s for the first 2.4 s. Usage: python tools/nfl_reference/bdb_onside_ball.py"""
import csv, collections, math, os, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'


def main(seasons):
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['specialTeamsPlayType'] == 'Kickoff'}
    pff = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'PFFScoutingData.csv')))}
    ons = {k for k in plays if pff.get(k, {}).get('kickType') in ('O', 'S')}
    speed, heading = [], []
    track = collections.defaultdict(list)
    for season in seasons:
        balls = collections.defaultdict(dict)
        with open(os.path.join(D, 'tracking%s.csv' % season)) as fh:
            for r in csv.DictReader(fh):
                if r['team'] != 'football':
                    continue
                k = (r['gameId'], r['playId'])
                if k in ons:
                    balls[k][int(r['frameId'])] = (float(r['x']), float(r['y']), r['event'], r['playDirection'])
        for k, fr in balls.items():
            kf = next((f for f in sorted(fr) if fr[f][2] in ('onside_kick', 'kickoff')), None)
            if kf is None:
                continue
            x0, y0, _e, pd = fr[kf]
            sign = 1.0 if pd == 'right' else -1.0
            last = fr[max(fr)]
            side = 1.0 if (last[1] - y0) * sign >= 0.0 else -1.0
            # ⚠️ FROM 0.2 s, NOT FROM THE EVENT: the kick event's frame comes before the foot meets the ball (as on a
            # field goal, `bdb_fg_flight.py`), so a speed over the first 0.3 s counts a moment the ball had not moved
            p2, p5 = fr.get(kf + 2), fr.get(kf + 5)
            if p2 is not None and p5 is not None:
                dx, dy = (p5[0] - p2[0]) * sign, (p5[1] - p2[1]) * sign * side
                speed.append(math.hypot(dx, dy) / 0.3)
                heading.append(math.degrees(math.atan2(dy, max(1e-6, dx))))
            for off in range(0, 25, 2):
                p = fr.get(kf + off)
                if p is not None:
                    track[off].append(math.hypot(p[0] - x0, p[1] - y0))
    q = lambda v: '  '.join('p%d %.1f' % (p, sorted(v)[int(p / 100 * len(v))]) for p in (10, 25, 50, 75, 90))
    print('onside kicks: %d' % len(speed))
    print('ground speed, 0.2-0.5 s after the event (yd/s): ' + q(speed))
    print('heading off straight, toward the kick side (degrees): ' + q(heading))
    print('ground distance from the tee:')
    for off in sorted(track):
        print('  %.1f s  p50 %.1f  (p25 %.1f p75 %.1f)' % (off / 10.0, st.median(track[off]),
                                                         sorted(track[off])[len(track[off]) // 4],
                                                         sorted(track[off])[3 * len(track[off]) // 4]))


if __name__ == '__main__':
    main(sys.argv[1:] or ['2018', '2019', '2020'])
