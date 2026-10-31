"""NFL defensive linemen after the throw (BDB 2019, all 22 tracked, completed passes): his velocity toward the catch
point at the throw and 0.3 / 0.6 / 1.0 / 1.5 / 2.0 s on, his speed then, and how long until he is running at the catch
point at 2 yd/s or more. Split by where it is caught: behind the line (screens) or past it.
   python -I tools/nfl_reference/bdb2019_line_after_throw.py [games]   (run from the repo root)"""
import csv, glob, math, os, sys, statistics as st
sys.path.insert(0, os.path.join(os.getcwd(), 'tools', 'nfl_reference'))
import bdb2019_end_runs as E, bdb2019_back_screen as B
DL = ('DE', 'DT', 'NT', 'DL')
TS = (0, 3, 6, 10, 15, 20)
def main(nGames):
    pos = {r['nflId']: r['PositionAbbr'] for r in csv.DictReader(open(os.path.join(E.D, 'players.csv')))}
    games = {r['gameId']: r for r in csv.DictReader(open(os.path.join(E.D, 'games.csv')))}
    ps = {}
    for r in csv.DictReader(open(os.path.join(E.D, 'plays.csv'))):
        if r['PassResult'] != 'C' or r['isPenalty'] == 'TRUE' or r['PassLength'] in ('', 'NA'): continue
        g = games.get(r['gameId'])
        if g: ps[(r['gameId'], r['playId'])] = 'home' if r['possessionTeam'] == g['homeTeamAbbr'] else 'away'
    out = {'behind': [], 'past': []}
    for path in sorted(glob.glob(os.path.join(E.D, 'tracking_gameId_*.csv')))[:nGames]:
        gid = os.path.basename(path)[16:26]
        for k, fr in E.track(path, {k for k in ps if k[0] == gid}).items():
            side = ps[k]; ids = sorted(fr); ev = {}
            for f in ids:
                for v in fr[f].values():
                    if v[3] not in ('NA', ''): ev.setdefault(v[3], f)
            snap, pf, cf = ev.get('ball_snap'), ev.get('pass_forward'), ev.get('pass_outcome_caught')
            if None in (snap, pf, cf) or 'ball' not in fr[snap] or 'ball' not in fr[cf]: continue
            off = [v for x, v in fr[snap].items() if x != 'ball' and v[2] == side]
            sx = 1.0 if st.mean(v[0] for v in off) < fr[snap]['ball'][0] else -1.0
            los = fr[snap]['ball'][0]
            px, py = fr[cf]['ball'][:2]
            kind = 'behind' if (px - los) * sx < 0.0 else 'past'
            for x, v in fr[pf].items():
                if x == 'ball' or v[2] == side or pos.get(x) not in DL: continue
                rec = {}
                for dt in TS:
                    f = pf + dt
                    if f not in fr or f - 1 not in fr or x not in fr[f] or x not in fr[f - 1] or f > ids[-1]: break
                    a, b = fr[f][x], fr[f - 1][x]
                    vx, vy = (a[0] - b[0]) * 10, (a[1] - b[1]) * 10
                    d = math.hypot(px - a[0], py - a[1])
                    rec[dt] = ((vx * (px - a[0]) + vy * (py - a[1])) / max(d, 1e-6), math.hypot(vx, vy), d)
                turn = None
                for f in range(pf, min(ids[-1], pf + 30) + 1):
                    if f in fr and f - 1 in fr and x in fr[f] and x in fr[f - 1]:
                        a, b = fr[f][x], fr[f - 1][x]
                        vx, vy = (a[0] - b[0]) * 10, (a[1] - b[1]) * 10
                        d = math.hypot(px - a[0], py - a[1])
                        if (vx * (px - a[0]) + vy * (py - a[1])) / max(d, 1e-6) >= 2.0:
                            turn = (f - pf) / 10.0; break
                rec['turn'] = turn; rec['flight'] = (cf - pf) / 10.0
                out[kind].append(rec)
    return out
def report(out, label):
    for kind, R in out.items():
        if not R: continue
        print('%s, caught %s the line: %d linemen, flight p50 %.1f s' % (label, kind, len(R), st.median(r['flight'] for r in R)))
        for dt in TS:
            v = [r[dt] for r in R if dt in r]
            if len(v) < 20: continue
            print('   +%.1f s after the throw: toward the catch point %.1f yd/s (p75 %.1f), speed %.1f (p75 %.1f), %.1f yd off' % (
                dt / 10, st.median(x[0] for x in v), sorted(x[0] for x in v)[3 * len(v) // 4], st.median(x[1] for x in v),
                sorted(x[1] for x in v)[3 * len(v) // 4], st.median(x[2] for x in v)))
        t = [r['turn'] for r in R]
        tt = sorted(x for x in t if x is not None)
        print('   running at the catch point (2+ yd/s) within 3 s: %d%%, at p25 / p50 / p75 %.1f / %.1f / %.1f s' % (
            100 * len(tt) // len(t), tt[len(tt) // 4], tt[len(tt) // 2], tt[3 * len(tt) // 4]))
if __name__ == '__main__':
    report(main(int(sys.argv[1]) if len(sys.argv) > 1 else 999), 'NFL')
