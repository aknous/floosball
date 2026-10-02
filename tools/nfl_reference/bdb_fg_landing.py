"""NFL Big Data Bowl 2022: where and when a short field goal comes down -- the launch angle, kick by kick.

Reference only -- licensed competition data, outside version control. Tracking is two dimensional, so a made kick's
height is never seen; but a kick that falls SHORT lands on the field, and its landing is in the ground track: the ball's
ground speed falls away when it hits (a bounce). The ground distance and the time it took, with the drag the ground track
gives, fix that kick's launch speed and angle. Usage: python tools/nfl_reference/bdb_fg_landing.py [2018 2019 2020]"""
import csv, collections, math, os, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'
KICK = {'field_goal_attempt', 'extra_point_attempt'}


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
             if r['specialTeamsPlayType'] == 'Field Goal' and r['specialTeamsResult'] == 'Kick Attempt No Good'
             and 'Short' in (r['playDescription'] or '')}
    for season in seasons:
        balls = collections.defaultdict(dict)
        with open(os.path.join(D, 'tracking%s.csv' % season)) as fh:
            for r in csv.DictReader(fh):
                k = (r['gameId'], r['playId'])
                if k in plays and r['team'] == 'football':
                    balls[k][int(r['frameId'])] = (float(r['x']), float(r['y']), r['event'])
        for k, fr in sorted(balls.items()):
            kickF = next((f for f in sorted(fr) if fr[f][2] in KICK), None)
            if kickF is None:
                continue
            x0, y0 = fr[kickF][0], fr[kickF][1]
            sp, s = [], []
            for off in range(1, 70):
                a, b = fr.get(kickF + off - 1), fr.get(kickF + off)
                if a is None or b is None:
                    break
                sp.append(math.hypot(b[0] - a[0], b[1] - a[1]) * 10.0)
                s.append(math.hypot(b[0] - x0, b[1] - y0))
            # the landing: the first frame, once it is well under way, where the ground speed falls below 60% of what
            # it was over the three frames before
            land = None
            for i in range(8, len(sp)):
                prev = sum(sp[i - 3:i]) / 3.0
                if prev > 5.0 and sp[i] < 0.6 * prev:
                    land = i
                    break
            L = kickDistance(plays[k])
            if land is None:
                print('  %s %s: %d yd, no landing found' % (k[0], k[1], L))
                continue
            print('  %d yd attempt: lands %.1f yd from the kick, %.1f s after it   (speeds %s)' % (
                L, s[land - 1], land / 10.0, ' '.join('%.0f' % v for v in sp[max(0, land - 4):land + 3])))


if __name__ == '__main__':
    main(sys.argv[1:] or ['2018'])
