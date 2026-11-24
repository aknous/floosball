"""NFL Big Data Bowl 2022: how much a field goal curves -- the ball's sideways track, kick by kick.

Reference only -- licensed competition data, outside version control. Tracking is two dimensional, and the ground track
carries the side to side as well as the distance: a ball that hooks bends away from the straight line it left on. For
each made kick (field goals and extra points), from the kick to the posts, this fits the ball's sideways position against
time, y = a + b t + c t^2 / 2, and reports c (its sideways acceleration, + to the kicker's left as he faces the posts) and
how far the track bows from the straight line between the kick and the posts. Then the same by kicker, to split his
usual curve from the kick-to-kick spread. Usage: python tools/nfl_reference/bdb_fg_curve.py [2018 2019 2020]"""
import collections
import csv
import math
import os
import statistics as st
import sys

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


def fit(ts, ys):
    """Least squares y = a + b t + c t^2/2: (c, residual rms)."""
    n = len(ts)
    X = [(1.0, t, t * t / 2.0) for t in ts]
    A = [[sum(X[k][i] * X[k][j] for k in range(n)) for j in range(3)] for i in range(3)]
    B = [sum(X[k][i] * ys[k] for k in range(n)) for i in range(3)]
    for i in range(3):                                   # Gauss-Jordan
        p = max(range(i, 3), key=lambda r: abs(A[r][i]))
        A[i], A[p], B[i], B[p] = A[p], A[i], B[p], B[i]
        for r in range(3):
            if r != i and A[i][i]:
                f = A[r][i] / A[i][i]
                A[r] = [A[r][j] - f * A[i][j] for j in range(3)]
                B[r] -= f * B[i]
    co = [B[i] / A[i][i] for i in range(3)]
    res = [ys[k] - (co[0] + co[1] * ts[k] + co[2] * ts[k] ** 2 / 2.0) for k in range(n)]
    return co[2], math.sqrt(sum(r * r for r in res) / n)


def main(seasons):
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['specialTeamsPlayType'] in ('Field Goal', 'Extra Point') and r['specialTeamsResult'] == 'Kick Attempt Good'}
    rows = []
    for season in seasons:
        balls = collections.defaultdict(dict)
        with open(os.path.join(D, 'tracking%s.csv' % season)) as fh:
            for r in csv.DictReader(fh):
                if r['team'] != 'football':
                    continue
                k = (r['gameId'], r['playId'])
                if k in plays:
                    balls[k][int(r['frameId'])] = (float(r['x']), float(r['y']), r['event'])
        for k, fr in balls.items():
            kickF = next((f for f in sorted(fr) if fr[f][2] in KICK), None)
            L = kickDistance(plays[k])
            if kickF is None or not L:
                continue
            x0, y0 = fr[kickF][0], fr[kickF][1]
            pts = []
            for off in range(0, 45):
                p = fr.get(kickF + off)
                if p is None:
                    break
                if math.hypot(p[0] - x0, p[1] - y0) > L - 1.0:
                    break                                # at the posts: the net and the stands come next
                pts.append((off / 10.0, p[0], p[1]))
            if len(pts) < 8:
                continue
            sx = 1.0 if pts[-1][1] > x0 else -1.0         # the kick's way along the field; his left is +y going +x
            ts = [t for t, _x, _y in pts[2:]]             # from 0.2 s: the first frames are the foot and the kick event
            ys = [sx * (y - y0) for _t, _x, y in pts[2:]]
            c, rms = fit(ts, ys)
            # the bow: the furthest the track sits off the straight line from the kick to where it reached the posts
            (_t1, x1, y1) = pts[-1]
            h = math.hypot(x1 - x0, y1 - y0) or 1.0
            bow = max((sx * ((x1 - x0) * (y - y0) - (y1 - y0) * (x - x0)) / h for _t, x, y in pts), key=abs)
            rows.append(dict(kicker=plays[k]['kickerId'], dist=L, c=c, rms=rms, bow=bow, T=pts[-1][0]))
    q = lambda v, f: sorted(v)[int(f * (len(v) - 1))]
    print('made kicks with a track to the posts: %d' % len(rows))
    for lo, hi in ((18, 30), (30, 40), (40, 50), (50, 70)):
        b = [r for r in rows if lo <= r['dist'] < hi]
        if not b:
            continue
        cs, bows = [r['c'] for r in b], [abs(r['bow']) for r in b]
        print('  %d-%d yd (n=%d): sideways accel p10/50/90 %+.2f/%+.2f/%+.2f yd/s^2, |c| p50 %.2f p90 %.2f; '
              'bow off the line |p50| %.2f p90 %.2f yd; fit rms p50 %.2f' % (
                  lo, hi - 1, len(b), q(cs, .1), q(cs, .5), q(cs, .9), q([abs(x) for x in cs], .5),
                  q([abs(x) for x in cs], .9), q(bows, .5), q(bows, .9), st.median(r['rms'] for r in b)))
    # by kicker: his usual curve and how much it varies kick to kick (kickers with 20+ tracked makes)
    by = collections.defaultdict(list)
    for r in rows:
        if r['dist'] >= 25:
            by[r['kicker']].append(r['c'])
    ks = {k: v for k, v in by.items() if len(v) >= 20}
    means = [st.mean(v) for v in ks.values()]
    sds = [st.pstdev(v) for v in ks.values()]
    print('kickers with 20+ tracked makes from 25+ yards: %d' % len(ks))
    if ks:
        print('  his usual (mean) sideways accel: p10/50/90 %+.2f/%+.2f/%+.2f; |mean| p50 %.2f p90 %.2f yd/s^2; '
              'left of the posts (draw for a right-footer) %d of %d' % (
                  q(means, .1), q(means, .5), q(means, .9), q([abs(m) for m in means], .5), q([abs(m) for m in means], .9),
                  sum(m > 0 for m in means), len(means)))
        print('  his kick-to-kick sd p50 %.2f (p10 %.2f p90 %.2f) yd/s^2' % (q(sds, .5), q(sds, .1), q(sds, .9)))


if __name__ == '__main__':
    main(sys.argv[1:] or ['2018'])
