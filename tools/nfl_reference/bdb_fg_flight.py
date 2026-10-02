"""NFL Big Data Bowl 2022: a field goal's ground track, for the launch angle tracking cannot see directly.

Reference only -- licensed competition data, outside version control. Tracking is two dimensional, so a kick's height is
never measured -- but drag acts along the ball's actual motion, so while it climbs the air takes ground speed off it
harder (by 1/cos of its climb angle) than at the top of the arc, where it moves level. The SHAPE of the ground track over
time therefore carries the launch angle. This prints, for made kicks in distance bands, the median ground distance from
the kick at each tenth of a second (until it reaches the posts), and for blocked kicks how far the ball had gone along
the ground, and how long after the kick, when it was blocked. Usage: python tools/nfl_reference/bdb_fg_flight.py
[2018|2019|2020 ...]"""
import csv, collections, math, os, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'
KICK = {'field_goal_attempt', 'extra_point_attempt'}
BLOCK = {'field_goal_blocked', 'extra_point_blocked'}


def kickDistance(r):
    if r['kickLength'] not in ('', 'NA'):
        return int(r['kickLength'])
    try:
        n = int(r['yardlineNumber'])
    except ValueError:
        return None
    return (100 - n if r['yardlineSide'] == r['possessionTeam'] else n) + 17


def main(seasons):
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['specialTeamsPlayType'] in ('Field Goal', 'Extra Point')}
    tracks = collections.defaultdict(lambda: collections.defaultdict(list))   # band -> frame offset -> [s]
    blocks = []
    for season in seasons:
        balls = collections.defaultdict(dict)       # play -> frame -> (x, y, event)
        with open(os.path.join(D, 'tracking%s.csv' % season)) as fh:
            for r in csv.DictReader(fh):
                if r['team'] != 'football':
                    continue
                k = (r['gameId'], r['playId'])
                if k in plays:
                    balls[k][int(r['frameId'])] = (float(r['x']), float(r['y']), r['event'])
        for k, fr in balls.items():
            kickF = next((f for f in sorted(fr) if fr[f][2] in KICK), None)
            if kickF is None:
                continue
            x0, y0 = fr[kickF][0], fr[kickF][1]
            res = plays[k]['specialTeamsResult']
            L = kickDistance(plays[k])
            if res == 'Blocked Kick Attempt':
                bf = next((f for f in sorted(fr) if fr[f][2] in BLOCK), None)
                if bf is not None and bf >= kickF:
                    blocks.append((math.hypot(fr[bf][0] - x0, fr[bf][1] - y0), (bf - kickF) / 10.0))
                continue
            if res != 'Kick Attempt Good' or not L:
                continue
            band = 'XP' if plays[k]['specialTeamsPlayType'] == 'Extra Point' else '%d-%d' % (L // 10 * 10, L // 10 * 10 + 9)
            for off in range(0, 45):
                p = fr.get(kickF + off)
                if p is None:
                    break
                s = math.hypot(p[0] - x0, p[1] - y0)
                if s > L - 1.0:
                    break                                  # at the posts: the net and the stands come next
                tracks[band][off].append(s)
    print('made kicks: median ground distance from the kick (yards) at each 0.1 s, and its count')
    for band in sorted(tracks, key=lambda b: (b != 'XP', b)):
        offs = [o for o in sorted(tracks[band]) if len(tracks[band][o]) >= 20]
        print('  %s (n=%d): %s' % (band, len(tracks[band][0]),
                                    ' '.join('%.1f' % st.median(tracks[band][o]) for o in offs)))
    print('blocked kicks: ground distance and time from the kick when blocked')
    for s, t in sorted(blocks):
        print('    %.1f yd  %.1f s' % (s, t))


if __name__ == '__main__':
    main(sys.argv[1:] or ['2018'])
