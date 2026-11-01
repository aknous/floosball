"""How an NFL handoff is made -- Big Data Bowl 2019 (2017 weeks 1-6, every player tracked, licensed, local reference only).

Designed runs with a `handoff` event, no penalty, by formation and by the hole the play-by-play names (middle / guard /
tackle / end). The carrier is the back nearest the ball at the handoff. With the offense attacking +x:
  * his depth at the snap, and at the handoff;
  * his speed at the handoff, and when it came (seconds after the snap);
  * how far he went sideways before it, and the length of his path.
And I-formation backfields at the snap: the quarterback, the lead back and the tailback (the two backs stacked behind
the quarterback, shallower and deeper).
Usage: python -I tools/nfl_reference/bdb2019_back_setup.py [games]   (run from the repo root)"""
import collections, csv, glob, math, os, re, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2019'
HOLE = re.compile(r'\b(left|right) (end|tackle|guard)\b|\bup the middle\b')


def plays():
    games = {r['gameId']: r for r in csv.DictReader(open(os.path.join(D, 'games.csv')))}
    out = {}
    for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
        if r['PassResult'] not in ('', 'NA') or r['isSTPlay'] == 'TRUE' or r['isPenalty'] == 'TRUE':
            continue
        g = games.get(r['gameId'])
        m = HOLE.search(r['playDescription'])
        if g is None or not m:
            continue
        hole = 'middle' if m.group(0) == 'up the middle' else m.group(2)
        out[(r['gameId'], r['playId'])] = (r['offenseFormation'], hole,
                                           'home' if r['possessionTeam'] == g['homeTeamAbbr'] else 'away')
    return out


def main(nGames=999):
    pos = {r['nflId']: r['PositionAbbr'] for r in csv.DictReader(open(os.path.join(D, 'players.csv')))}
    info = plays()
    runs = collections.defaultdict(list)
    iForm = []
    for path in sorted(glob.glob(os.path.join(D, 'tracking_gameId_*.csv')))[:nGames]:
        fr = collections.defaultdict(lambda: collections.defaultdict(dict))
        with open(path) as fh:
            for r in csv.DictReader(fh):
                k = (r['gameId'], r['playId'])
                if k in info and r['x'] != 'NA':
                    who = 'ball' if r['nflId'] in ('', 'NA') else r['nflId']
                    fr[k][int(r['frame.id'])][who] = (float(r['x']), float(r['y']), r['team'], r['event'],
                                                       float(r['s']) if r['s'] not in ('', 'NA') else 0.0)
        for k, F in fr.items():
            ev = {}
            for f in sorted(F):
                for v in F[f].values():
                    if v[3] not in ('NA', ''):
                        ev.setdefault(v[3], f)
            sn, ho = ev.get('ball_snap'), ev.get('handoff')
            if sn is None or 'ball' not in F[sn]:
                continue
            form, hole, side = info[k]
            los, by = F[sn]['ball'][0], F[sn]['ball'][1]
            offs = [n for n, v in F[sn].items() if n != 'ball' and v[2] == side]
            sx = 1.0 if st.mean(F[sn][n][0] for n in offs) < los else -1.0
            depth = lambda v: (los - v[0]) * sx
            if form == 'I_FORM':
                q = [F[sn][n] for n in offs if pos.get(n) == 'QB']
                if q:
                    behind = sorted((depth(F[sn][n]), abs(F[sn][n][1] - by)) for n in offs
                                    if depth(F[sn][n]) > depth(q[0]) + 1.0 and abs(F[sn][n][1] - by) < 2.5)
                    if len(behind) >= 2:
                        iForm.append((depth(q[0]), behind[0][0], behind[0][1], behind[-1][0]))
            if ho is None or 'ball' not in F[ho]:
                continue
            b = F[ho]['ball']
            backs = [n for n in offs if pos.get(n) in ('RB', 'FB', 'HB') and n in F[ho]]
            if not backs:
                continue
            c = min(backs, key=lambda n: math.hypot(F[ho][n][0] - b[0], F[ho][n][1] - b[1]))
            if math.hypot(F[ho][c][0] - b[0], F[ho][c][1] - b[1]) > 1.5:
                continue
            walked, prev = 0.0, None
            for f in range(sn, ho + 1):
                if c in F.get(f, {}):
                    p = F[f][c]
                    if prev:
                        walked += math.hypot(p[0] - prev[0], p[1] - prev[1])
                    prev = p
            runs[(form, hole)].append((depth(F[sn][c]), depth(F[ho][c]), F[ho][c][4], (ho - sn) / 10.0,
                                       abs(F[ho][c][1] - F[sn][c][1]), walked))
    for (form, hole), v in sorted(runs.items(), key=lambda kv: -len(kv[1])):
        if len(v) < 60:
            continue
        m = lambda i: st.median(x[i] for x in v)
        print('NFL %-10s %-6s n %4d | back at the snap %.1f deep | at the handoff %.1f deep, %.1f yd/s, %.2f s | '
              'sideways %.1f yd, path %.1f yd' % (form, hole, len(v), m(0), m(1), m(2), m(3), m(4), m(5)))
    if iForm:
        m = lambda i: st.median(x[i] for x in iForm)
        print('NFL I-form runs at the snap (n %d): quarterback %.1f deep, lead back %.1f deep and %.1f off the ball, '
              'tailback %.1f deep' % (len(iForm), m(0), m(1), m(2), m(3)))


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 999)
