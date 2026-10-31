"""NFL WR/TE screens (BDB 2019, all 22 tracked): a completed pass to a WR/TE caught behind the line. The 3 nearest
defenders at the throw, catch, +0.5, +1.0 s: distance, speed, closing, blocked (an offensive man within 1.2 yd), group;
the carrier's width from the ball at the snap; the tackler's group.  python -I tools/nfl_reference/bdb2019_wr_screen_defenders.py [games]   (run from the repo root)"""
import csv, glob, math, os, re, sys, statistics as st, json, collections
sys.path.insert(0, os.path.join(os.getcwd(), 'tools', 'nfl_reference'))
import bdb2019_end_runs as E, bdb2019_back_screen as B
DL = ('DE', 'DT', 'NT', 'DL'); LB = ('LB', 'ILB', 'OLB', 'MLB')
def grp(p): return 'DL' if p in DL else 'LB' if p in LB else 'DB'
def main(nGames=999):
    pl = list(csv.DictReader(open(os.path.join(E.D, 'players.csv'))))
    pos = {r['nflId']: r['PositionAbbr'] for r in pl}
    short = {r['nflId']: (r['FirstName'][:1] + '.' + r['LastName']).replace(' ', '') for r in pl}
    ps = B.candidates(); rows = []
    for path in sorted(glob.glob(os.path.join(E.D, 'tracking_gameId_*.csv')))[:nGames]:
        gid = os.path.basename(path)[16:26]
        for k, fr in E.track(path, {k for k in ps if k[0] == gid}).items():
            p = ps[k]; ids = sorted(fr); ev = {}
            for f in ids:
                for v in fr[f].values():
                    if v[3] not in ('NA', ''): ev.setdefault(v[3], f)
            snap, cf, pf = ev.get('ball_snap'), ev.get('pass_outcome_caught'), ev.get('pass_forward')
            if None in (snap, cf, pf) or 'ball' not in fr[snap] or 'ball' not in fr[cf]: continue
            side = p['side']
            off = {x: v for x, v in fr[snap].items() if x != 'ball' and v[2] == side}
            sx = 1.0 if st.mean(v[0] for v in off.values()) < fr[snap]['ball'][0] else -1.0
            los, by0 = fr[snap]['ball'][0], fr[snap]['ball'][1]
            bx, byy = fr[cf]['ball'][:2]
            mine = [x for x, v in fr[cf].items() if x != 'ball' and v[2] == side]
            car = min(mine, key=lambda x: math.hypot(fr[cf][x][0] - bx, fr[cf][x][1] - byy))
            if pos.get(car) not in ('WR', 'TE'): continue
            if (fr[cf][car][0] - los) * sx >= 0.0: continue
            end = min((ev[e] for e in ('tackle', 'out_of_bounds', 'touchdown', 'fumble') if e in ev and ev[e] > cf), default=ids[-1])
            rec = {'width': abs(fr[cf][car][1] - by0)}
            for lab, f in (('throw', pf), ('catch', cf), ('0.5', cf + 5), ('1.0', cf + 10)):
                if f > end or f not in fr or f - 1 not in fr or car not in fr[f] or car not in fr[f - 1]: break
                c, c0 = fr[f][car], fr[f - 1][car]
                cvx, cvy = (c[0] - c0[0]) * 10, (c[1] - c0[1]) * 10
                o = [fr[f][x] for x in fr[f] if x not in ('ball', car) and fr[f][x][2] == side]
                ds = []
                for x, v in fr[f].items():
                    if x == 'ball' or v[2] == side or x not in fr[f - 1]: continue
                    u = fr[f - 1][x]; vx, vy = (v[0] - u[0]) * 10, (v[1] - u[1]) * 10
                    d = math.hypot(v[0] - c[0], v[1] - c[1])
                    ux, uy = (c[0] - v[0]) / max(d, 1e-6), (c[1] - v[1]) / max(d, 1e-6)
                    ds.append((d, math.hypot(vx, vy), (vx - cvx) * ux + (vy - cvy) * uy,
                               any(math.hypot(v[0] - w[0], v[1] - w[1]) <= 1.2 for w in o), grp(pos.get(x))))
                ds.sort()
                rec[lab] = {'near3': ds[:3], 'freeNear': next((z[0] for z in ds if not z[3]), 99.0), 'cs': math.hypot(cvx, cvy)}
            names = [nm.strip().replace(' ', '') for t in p['tacklers'] for nm in re.split(r'[;,]', t)]
            tk = [x for x in fr[cf] if x != 'ball' and fr[cf][x][2] != side and short.get(x) in names]
            rec['tk'] = grp(pos.get(tk[0])) if tk else None
            rec['yac'] = p['yac']
            if 'catch' in rec: rows.append(rec)
    return rows
def report(rows, label):
    print(label, len(rows), ' width from the ball p50 %.1f' % st.median(r['width'] for r in rows),
          ' YAC mean %.1f' % st.mean(r['yac'] for r in rows if r['yac'] is not None))
    for lab in ('throw', 'catch', '0.5', '1.0'):
        R = [r[lab] for r in rows if lab in r]; m = lambda v: round(st.median(v), 2)
        n1 = [r['near3'][0] for r in R]
        print('  %-5s n %d | nearest %.1f yd (blocked %d%%), speed %.1f, closing %.1f | 3 nearest speed %.1f closing %.1f blocked %d%% | nearest free %.1f | carrier %.1f | nearest is %s' % (
            lab, len(R), m([x[0] for x in n1]), 100 * sum(x[3] for x in n1) // len(n1), m([x[1] for x in n1]), m([x[2] for x in n1]),
            m([x[1] for r in R for x in r['near3']]), m([x[2] for r in R for x in r['near3']]),
            100 * sum(x[3] for r in R for x in r['near3']) // sum(len(r['near3']) for r in R), m([r['freeNear'] for r in R]), m([r['cs'] for r in R]),
            dict(collections.Counter(x[4] for x in n1).most_common())))
    for lab in ('throw', 'catch', '0.5', '1.0'):
        R = [r[lab] for r in rows if lab in r]
        for g in ('DL', 'LB', 'DB'):
            v = [x for r in R for x in r['near3'] if x[4] == g]
            if v: print('   %-5s %s in the 3 nearest: %d, dist %.1f speed %.1f closing %.1f' % (lab, g, len(v), st.median(x[0] for x in v), st.median(x[1] for x in v), st.median(x[2] for x in v)))
    print('  tackled by', dict(collections.Counter(r['tk'] for r in rows).most_common()))
if __name__ == '__main__':
    rows = main(int(sys.argv[1]) if len(sys.argv) > 1 else 999)
    report(rows, 'NFL WR/TE screens behind the line (BDB 2019)')
