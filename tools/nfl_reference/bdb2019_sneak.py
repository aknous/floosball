"""The NFL quarterback sneak -- Big Data Bowl 2019 (2017 weeks 1-6, every player tracked, licensed, local reference only).

A sneak is a quarterback run up the middle or over a guard or tackle (the play-by-play's own words) from under centre (not
shotgun or pistol) with 3 or fewer to go, not a scramble or a kneel, no penalty. From the snap, with the offense attacking +x and depth measured past the line of scrimmage:
  * when he reaches the line, and how fast he is going then -- or how deep he got if he never did;
  * first contact: the first defender within `CONTACT` yards of him, when and how deep;
  * at the line: defenders within 2 yards of him, and FREE ones (no offensive player within `BLOCKED` of them) within 3;
  * the gain.
Usage: python -I tools/nfl_reference/bdb2019_sneak.py [games]   (run from the repo root)"""
import csv, glob, math, os, re, statistics as st, sys

sys.path.insert(0, os.path.join(os.getcwd(), 'tools', 'nfl_reference'))
import bdb2019_end_runs as E

CONTACT = 1.0
BLOCKED = 1.2
RUN = re.compile(r'\) ([A-Z]\.[A-Za-z\'\-]+) (up the middle|left guard|right guard|left tackle|right tackle)')


def sneaks():
    qbs = [r for r in csv.DictReader(open(os.path.join(E.D, 'players.csv'))) if r['PositionAbbr'] == 'QB']
    byShort = {}
    for r in qbs:
        byShort.setdefault(r['FirstName'][0] + '.' + r['LastName'], set()).add(r['nflId'])
    games = {r['gameId']: r for r in csv.DictReader(open(os.path.join(E.D, 'games.csv')))}
    out = {}
    for r in csv.DictReader(open(os.path.join(E.D, 'plays.csv'))):
        d = r['playDescription']
        if r['PassResult'] not in ('', 'NA') or r['isSTPlay'] == 'TRUE' or r['isPenalty'] == 'TRUE':
            continue
        m = RUN.search(d)
        if not m or m.group(1) not in byShort or 'scrambles' in d or 'kneels' in d or 'Aborted' in d:
            continue
        if r['offenseFormation'] in ('SHOTGUN', 'PISTOL') or int(r['yardsToGo']) > 3:
            continue                                  # a designed run from the gun, not a sneak
        g = games.get(r['gameId'])
        if g is None:
            continue
        side = 'home' if r['possessionTeam'] == g['homeTeamAbbr'] else 'away'
        out[(r['gameId'], r['playId'])] = (byShort[m.group(1)], side, int(r['yardsToGo']), int(r['PlayResult']))
    return out


def main(nGames=999):
    want = sneaks()
    rows = []
    for path in sorted(glob.glob(os.path.join(E.D, 'tracking_gameId_*.csv')))[:nGames]:
        gid = os.path.basename(path)[16:26]
        mine = {k for k in want if k[0] == gid}
        if not mine:
            continue
        for k, fr in E.track(path, mine).items():
            ids, side, ytg, result = want[k]
            frames = sorted(fr)
            snap = next((f for f in frames for v in fr[f].values() if v[3] == 'ball_snap'), None)
            if snap is None or 'ball' not in fr[snap]:
                continue
            qb = next((n for n in fr[snap] if n in ids), None)
            if qb is None:
                continue
            los = fr[snap]['ball'][0]
            off = [v for n, v in fr[snap].items() if n != 'ball' and v[2] == side]
            sx = 1.0 if st.mean(v[0] for v in off) < los else -1.0
            rec = {'ytg': ytg, 'yards': result, 'cross': None, 'contact': None, 'deepest': -99.0}
            prev = None
            for f in frames:
                if f < snap or qb not in fr[f]:
                    continue
                q = fr[f][qb]
                dep = (q[0] - los) * sx
                rec['deepest'] = max(rec['deepest'], dep)
                speed = math.hypot(q[0] - prev[0], q[1] - prev[1]) * 10.0 if prev else 0.0
                prev = q
                defs = [v for n, v in fr[f].items() if n != 'ball' and v[2] != side and v[2] != 'ball']
                offs = [v for n, v in fr[f].items() if n not in ('ball', qb) and v[2] == side]
                if rec['contact'] is None and any(math.hypot(v[0] - q[0], v[1] - q[1]) <= CONTACT for v in defs):
                    rec['contact'] = ((f - snap) / 10.0, dep, speed)
                if rec['cross'] is None and dep >= 0.0:
                    free = [v for v in defs if not any(math.hypot(v[0] - o[0], v[1] - o[1]) <= BLOCKED for o in offs)]
                    rec['cross'] = ((f - snap) / 10.0, speed, sum(1 for v in defs if math.hypot(v[0] - q[0], v[1] - q[1]) <= 2.0),
                                    sum(1 for v in free if math.hypot(v[0] - q[0], v[1] - q[1]) <= 3.0))
            rows.append(rec)
    n = len(rows)
    y = sorted(r['yards'] for r in rows)
    print('NFL sneaks (QB runs inside, BDB 2019): %d | yards mean %.2f p50 %d p90 %d, 5+ %d%%, stuffed %d%%' % (
        n, st.mean(y), y[n // 2], y[int(0.9 * n)], 100 * sum(v >= 5 for v in y) // n, 100 * sum(v <= 0 for v in y) // n))
    ct = [r['contact'] for r in rows if r['contact']]
    print('   first contact %d%% of sneaks, at p50 %.2f s, depth %+.1f, his speed %.1f yd/s' % (
        100 * len(ct) // n, st.median(c[0] for c in ct), st.median(c[1] for c in ct), st.median(c[2] for c in ct)))
    cr = [r['cross'] for r in rows if r['cross']]
    print('   crossed the line %d%%: at p50 %.2f s, speed %.1f yd/s, defenders within 2 yd %.0f, FREE defenders within 3 yd %.0f' % (
        100 * len(cr) // n, st.median(c[0] for c in cr), st.median(c[1] for c in cr), st.median(c[2] for c in cr), st.median(c[3] for c in cr)))
    print('   deepest point past the line p25 %.1f p50 %.1f p75 %.1f' % tuple(sorted(r['deepest'] for r in rows)[int(q * n)] for q in (0.25, 0.5, 0.75)))


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 999)
