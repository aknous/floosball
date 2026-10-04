"""NFL end runs (Big Data Bowl 2019, licensed, local reference only): seconds from the snap to the handoff, and the
linebackers' speed toward the run's sideline at each tenth of a second from the snap -- when do they start to flow.
Usage: python tools/nfl_reference/bdb2019_lb_start.py [games]"""
import collections, csv, glob, math, os, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bdb2019_end_runs as E
from bdb2019_sweep_flow import GROUP


def main(nGames=999):
    pos = {r['nflId']: GROUP.get(r['PositionAbbr']) for r in csv.DictReader(open(os.path.join(E.D, 'players.csv')))}
    ps = {k: v for k, v in E.plays().items() if v['gap'] == 'end'}
    hand = []
    flow = collections.defaultdict(list)
    for path in sorted(glob.glob(os.path.join(E.D, 'tracking_gameId_*.csv')))[:nGames]:
        gid = os.path.basename(path)[16:26]
        for k, fr in E.track(path, {k for k in ps if k[0] == gid}).items():
            ids = sorted(fr)
            ev = {}
            for f in ids:
                for v in fr[f].values():
                    if v[3] not in ('NA', ''):
                        ev.setdefault(v[3], f)
            snap, h = ev.get('ball_snap'), ev.get('handoff')
            if snap is None or h is None:
                continue
            hand.append((h - snap) * 0.1)
            side = ps[k]['side']
            end = min((ev[e] for e in ('tackle', 'out_of_bounds', 'touchdown') if e in ev), default=ids[-1])
            f2 = min(ids, key=lambda f: abs(f - (h + 3)))
            b2 = fr[f2].get('ball')
            if b2 is None:
                continue
            car = min((x for x, v in fr[f2].items() if x != 'ball' and v[2] == side),
                      key=lambda x: math.hypot(fr[f2][x][0] - b2[0], fr[f2][x][1] - b2[1]))
            last = max(f for f in ids if f <= end and car in fr[f])
            out = 1.0 if fr[last][car][1] >= fr[h][car][1] else -1.0
            for dt in range(0, 13):
                f = snap + dt
                if f - 1 not in fr or f + 1 not in fr:
                    continue
                for who, v in fr[f].items():
                    if who == 'ball' or v[2] == side or pos.get(who) != 'LB':
                        continue
                    if who in fr[f - 1] and who in fr[f + 1]:
                        flow[dt].append(out * (fr[f + 1][who][1] - fr[f - 1][who][1]) / 0.2)
    q = lambda v, p: sorted(v)[int(p * len(v))]
    print('snap to handoff (s): p25 %.1f  p50 %.1f  p75 %.1f  (n %d)' % (q(hand, .25), q(hand, .5), q(hand, .75), len(hand)))
    print('linebackers toward the run\'s sideline after the snap (yd/s, median):')
    print('  ' + '  '.join('%.1fs %+.1f' % (dt * 0.1, st.median(flow[dt])) for dt in sorted(flow)))


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 999)
