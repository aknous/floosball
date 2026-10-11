"""Run-play moments for the replay scorecard (`tools/viewer/replay_scorecard.py`) -- NFL Big Data Bowl 2019 (2017
weeks 1-6, every player tracked; licensed, local reference only). The designed runs `bdb2019_end_runs.plays` keeps.

Two moments per run, every player on the field in each (the quarterback left out: he has handed it off):
- HANDOFF: the handoff frame -- the whole run from there;
- PAST THE LINE: the first frame the carrier is 2+ yd past the line of scrimmage with the nearest defender closing on
  him and the meeting 0.6-1.1 s off -- the open-field half of a run, the same window as the catch situations.
Each player in the sim's frame: x yards from the offense's own goal line toward the one it attacks, y across from the
middle; velocity from the frames either side (this set has no facing, so a player faces the way he moves, and a man
standing faces the other team's goal line). What really happened: the run's yards (PlayResult), stuffed (no gain or a
loss), how it ended, first contact (a defender within 1 yd of the carrier: seconds after the handoff, yards past the
line), and from PAST THE LINE the yards after that moment and whether that defender got within a yard.

⚠️ THE STATES ARE NFL DATA: they go under `data/datasets/` (git-excluded) and are never committed.
Usage: python tools/nfl_reference/bdb2019_run_states.py OUT [first-game-index count]"""
import csv, glob, json, math, os, sys
import statistics as st

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bdb2019_end_runs as E

STATES = '/Users/andrew/Projects/floosball/data/datasets/derived/run_states.jsonl'
HALF_WIDTH = 160.0 / 6.0
CONTACT = 1.0
WINDOW = (0.6, 1.1)
PAST_LINE = 2.0


def _sim(x, y, sx):
    return (x - 10.0, y - HALF_WIDTH) if sx > 0 else (110.0 - x, HALF_WIDTH - y)


def statesFor(paths):
    pos = {r['nflId']: r['PositionAbbr'] for r in csv.DictReader(open(os.path.join(E.D, 'players.csv')))}
    ps = E.plays()
    for path in paths:
        gid = os.path.basename(path)[16:26]
        for k, fr in E.track(path, {k for k in ps if k[0] == gid}).items():
            p = ps[k]
            ids = sorted(fr)
            ev = {}
            for f in ids:
                for v in fr[f].values():
                    if v[3] not in ('NA', ''):
                        ev.setdefault(v[3], f)
            snap, hand = ev.get('ball_snap'), ev.get('handoff')
            if snap is None or hand is None or 'ball' not in fr[snap]:
                continue
            endEv = min(((ev[e], e) for e in ('tackle', 'out_of_bounds', 'touchdown') if e in ev), default=None)
            end = endEv[0] if endEv else ids[-1]
            side = p['side']
            ball = fr[snap]['ball']
            off = [v for kk, v in fr[snap].items() if kk != 'ball' and v[2] == side]
            sx = 1.0 if st.mean(v[0] for v in off) < ball[0] else -1.0
            los = ball[0]
            f2 = min(ids, key=lambda f: abs(f - (hand + 3)))
            b2 = fr[f2].get('ball')
            if b2 is None:
                continue
            car = min((x for x, v in fr[f2].items() if x != 'ball' and v[2] == side),
                      key=lambda x: math.hypot(fr[f2][x][0] - b2[0], fr[f2][x][1] - b2[1]))
            losSim = _sim(los, 0.0, sx)[0]

            def state(f):
                men = []
                for nid, v in fr[f].items():
                    if nid == 'ball':
                        continue
                    a, b = fr.get(f - 1, {}).get(nid), fr.get(f + 1, {}).get(nid)
                    vx = vy = 0.0
                    if a and b:
                        vx, vy = (b[0] - a[0]) / 0.2 * sx, (b[1] - a[1]) / 0.2 * sx
                    x, y = _sim(v[0], v[1], sx)
                    offense = v[2] == side
                    sp = math.hypot(vx, vy)
                    fx, fy = (vx / sp, vy / sp) if sp > 0.5 else ((1.0, 0.0) if offense else (-1.0, 0.0))
                    men.append(dict(nflId=int(nid), position=pos.get(nid, ''), offense=offense,
                                    carrier=nid == car, x=x, y=y, vx=vx, vy=vy, fx=fx, fy=fy))
                return [m for m in men if not (m['offense'] and m['position'] == 'QB' and not m['carrier'])]

            # first contact after the handoff
            first = None
            for f in ids:
                if f < hand or f > end or car not in fr[f]:
                    continue
                cx, cy = fr[f][car][0], fr[f][car][1]
                if any(x != 'ball' and v[2] != side and math.hypot(v[0] - cx, v[1] - cy) <= CONTACT
                       for x, v in fr[f].items()):
                    first = ((f - hand) / 10.0, (cx - los) * sx)
                    break
            common = dict(gameId=int(gid), playId=int(k[1]), yards=p['yards'], stuffed=int(p['yards'] <= 0),
                          ended=endEv[1] if endEv else 'none', los=losSim, gap=p['gap'],
                          firstContact=first)
            if car in fr[hand]:
                yield dict(common, kind='run_handoff', men=state(hand), seconds=(end - hand) / 10.0)
            # past the line, a defender closing
            for f in ids:
                if f <= hand or f > end - 5 or car not in fr[f] or f - 1 not in fr or car not in fr[f - 1]:
                    continue
                cx, cy = fr[f][car][0], fr[f][car][1]
                depth = (cx - los) * sx
                if depth < PAST_LINE:
                    continue
                cvx, cvy = (cx - fr[f - 1][car][0]) * 10.0, (cy - fr[f - 1][car][1]) * 10.0
                dfs = [(x, v) for x, v in fr[f].items() if x != 'ball' and v[2] != side]
                if not dfs:
                    break
                dn, dv = min(dfs, key=lambda t: math.hypot(t[1][0] - cx, t[1][1] - cy))
                if f - 1 not in fr or dn not in fr[f - 1]:
                    break
                dvx, dvy = (dv[0] - fr[f - 1][dn][0]) * 10.0, (dv[1] - fr[f - 1][dn][1]) * 10.0
                lx, ly = dv[0] - cx, dv[1] - cy
                n = math.hypot(lx, ly) or 1e-6
                closing = ((cvx - dvx) * lx + (cvy - dvy) * ly) / n
                if closing <= 0.5 or not (WINDOW[0] <= n / closing <= WINDOW[1]):
                    continue
                reached = any(dn in fr.get(g, {}) and car in fr.get(g, {}) and
                              math.hypot(fr[g][dn][0] - fr[g][car][0], fr[g][dn][1] - fr[g][car][1]) <= CONTACT
                              for g in range(f, end + 1))
                yield dict(common, kind='run_open', men=state(f), seconds=(end - f) / 10.0, focus=int(dn),
                           depth=depth, after=p['yards'] - depth, contact=int(reached))
                break


if __name__ == '__main__':
    out = sys.argv[1] if len(sys.argv) > 1 else STATES
    paths = sorted(glob.glob(os.path.join(E.D, 'tracking_gameId_*.csv')))
    if len(sys.argv) > 3:
        a, b = int(sys.argv[2]), int(sys.argv[3])
        paths = paths[a:a + b]
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w') as fh:
        for s in statesFor(paths):
            fh.write(json.dumps(s) + '\n')
