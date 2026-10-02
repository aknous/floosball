"""NFL Big Data Bowl 2022: do field goals come out low, and how often.

Reference only -- licensed competition data, outside version control. A kick's height is never tracked, but a ball
launched flatter carries more of its speed along the ground: at the same leg, 42 degrees puts about 30 yd/s along the
ground and 25 degrees about 36. So each kick's early ground speed (from 0.2 to 0.5 s after the kick event, once the
foot has met it) is a reading of how low it came out, mixed with how hard it was struck. This prints that distribution,
the same for blocked kicks, and what the low tail did. Usage: python tools/nfl_reference/bdb_fg_lowkicks.py [seasons]"""
import csv, collections, math, os, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'
KICK = {'field_goal_attempt', 'extra_point_attempt'}


def main(seasons):
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['specialTeamsPlayType'] in ('Field Goal', 'Extra Point')}
    rows = []
    for season in seasons:
        balls = collections.defaultdict(dict)
        with open(os.path.join(D, 'tracking%s.csv' % season)) as fh:
            for r in csv.DictReader(fh):
                k = (r['gameId'], r['playId'])
                if k in plays and r['team'] == 'football':
                    balls[k][int(r['frameId'])] = (float(r['x']), float(r['y']), r['event'])
        for k, fr in balls.items():
            kf = next((f for f in sorted(fr) if fr[f][2] in KICK), None)
            if kf is None or kf + 5 not in fr or kf + 2 not in fr:
                continue
            a, b = fr[kf + 2], fr[kf + 5]
            rows.append((math.hypot(b[0] - a[0], b[1] - a[1]) / 0.3, plays[k]['specialTeamsResult'],
                         plays[k]['playDescription'] or ''))
    good = sorted(v for v, res, d in rows if res == 'Kick Attempt Good')
    print('made kicks, ground speed 0.2-0.5 s after the kick (yd/s), n=%d:' % len(good))
    print('  ' + '  '.join('p%d %.1f' % (p, good[min(len(good) - 1, int(p / 100 * len(good)))])
                           for p in (1, 5, 10, 25, 50, 75, 90, 95, 99)))
    hist = collections.Counter(int(v) for v in good)
    print('  histogram: ' + ' '.join('%d:%d' % (s, hist[s]) for s in range(20, 42)))
    blk = sorted(v for v, res, d in rows if res == 'Blocked Kick Attempt')
    print('blocked kicks (n=%d): %s' % (len(blk), ' '.join('%.0f' % v for v in blk)))
    for lo in (33.0, 35.0, 37.0):
        tail = [(res, d) for v, res, d in rows if v >= lo]
        if tail:
            c = collections.Counter(res for res, d in tail)
            print('kicks at %.0f+ yd/s along the ground: %d (%.1f%% of all), %s' % (
                lo, len(tail), 100.0 * len(tail) / len(rows), dict(c)))


if __name__ == '__main__':
    main(sys.argv[1:] or ['2018'])
