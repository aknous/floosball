"""NFL Big Data Bowl 2022: the kicker's approach on a field goal or extra point.

Reference only -- licensed competition data, outside version control. The kicker (`kickerId`) from the snap to the
kick: his distance from where the ball is kicked, and his speed, each tenth of a second after the snap, and when he
starts moving. Usage: python tools/nfl_reference/bdb_fg_kicker.py [2018]"""
import csv, collections, math, os, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'
KICK = {'field_goal_attempt', 'extra_point_attempt'}


def main(season='2018'):
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['specialTeamsPlayType'] in ('Field Goal', 'Extra Point') and r['kickerId'] not in ('', 'NA')}
    frames = collections.defaultdict(dict)
    with open(os.path.join(D, 'tracking%s.csv' % season)) as fh:
        for r in csv.DictReader(fh):
            k = (r['gameId'], r['playId'])
            if k not in plays:
                continue
            f = int(r['frameId'])
            if r['team'] == 'football':
                frames[k].setdefault(f, {})['ball'] = (float(r['x']), float(r['y']), r['event'])
            elif r['nflId'] == plays[k]['kickerId']:
                frames[k].setdefault(f, {})['k'] = (float(r['x']), float(r['y']), float(r['s']))
    dist, speed, starts, atKick = collections.defaultdict(list), collections.defaultdict(list), [], []
    for k, fr in frames.items():
        snap = next((f for f in sorted(fr) if 'ball' in fr[f] and fr[f]['ball'][2] == 'ball_snap'), None)
        kick = next((f for f in sorted(fr) if 'ball' in fr[f] and fr[f]['ball'][2] in KICK), None)
        if snap is None or kick is None or 'ball' not in fr.get(kick, {}):
            continue
        bx, by = fr[kick]['ball'][0], fr[kick]['ball'][1]
        moved = None
        for off in range(0, kick - snap + 3):
            p = fr.get(snap + off, {}).get('k')
            if p is None:
                continue
            dist[off].append(math.hypot(p[0] - bx, p[1] - by))
            speed[off].append(p[2])
            if moved is None and p[2] >= 1.0:
                moved = off / 10.0
        if moved is not None:
            starts.append(moved)
        p = fr[kick].get('k')
        if p is not None:
            atKick.append(math.hypot(p[0] - bx, p[1] - by))
    print('kicker, each 0.1 s after the snap: median distance from where the ball is kicked, and speed (yd/s)')
    for off in sorted(dist):
        if len(dist[off]) >= 50:
            print('  %.1f s  %.2f yd  %.1f yd/s  (n=%d)' % (off / 10.0, st.median(dist[off]), st.median(speed[off]), len(dist[off])))
    s = sorted(starts)
    print('starts moving (1 yd/s): p10 %.1f p50 %.1f p90 %.1f s after the snap' % (s[len(s) // 10], s[len(s) // 2], s[9 * len(s) // 10]))
    a = sorted(atKick)
    print('at the kick, from the ball: p10 %.2f p50 %.2f p90 %.2f yd' % (a[len(a) // 10], a[len(a) // 2], a[9 * len(a) // 10]))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else '2018')
