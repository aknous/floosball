"""What a spike and a kneel look like -- NFL (Big Data Bowl 2019, 2017 weeks 1-6, every player tracked, licensed, local
reference only).

Plays the play-by-play calls a kneel ('kneels') or a spike ('spiked'). For each: the quarterback's depth behind the line
at the snap, and how many of his teammates are within 3 yards of him then (the victory formation); the time from the
snap to the act (`qb_kneel`, or `pass_forward` for the spike) and his depth at it; the defenders who RUSH (moving
toward him faster than 2 yd/s at some point in the first second) and the nearest defender at the act; the yards.
Usage: python tools/nfl_reference/bdb2019_spike_kneel.py [games]"""
import collections, csv, glob, math, os, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2019'


def q(v):
    v = sorted(x for x in v if x is not None)
    if not v:
        return '-'
    return 'p25 %.2f p50 %.2f p75 %.2f' % (v[len(v) // 4], v[len(v) // 2], v[3 * len(v) // 4])


def main(nGames=999):
    pos = {r['nflId']: r['PositionAbbr'] for r in csv.DictReader(open(os.path.join(D, 'players.csv')))}
    games = {r['gameId']: r for r in csv.DictReader(open(os.path.join(D, 'games.csv')))}
    plays = {}
    for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
        d = r['playDescription']
        if 'kneels' in d or 'spiked' in d:
            plays[(r['gameId'], r['playId'])] = (('kneel' if 'kneels' in d else 'spike'), r)
    rows = collections.defaultdict(list)
    for path in sorted(glob.glob(os.path.join(D, 'tracking_gameId_*.csv')))[:nGames]:
        fr = collections.defaultdict(lambda: collections.defaultdict(dict))
        for r in csv.DictReader(open(path)):
            k = (r['gameId'], r['playId'])
            if k in plays and r['x'] not in ('NA', ''):
                fr[k][int(r['frame.id'])][r['nflId'] if r['team'] != 'ball' else 'ball'] = (
                    float(r['x']), float(r['y']), r['team'], r['event'], float(r['s'] or 0), float(r['dir'] or 0)
                    if r['dir'] not in ('NA', '') else 0.0)
        for k, frames in fr.items():
            kind, p = plays[k]
            ids = sorted(frames)
            ev = {}
            for f in ids:
                for v in frames[f].values():
                    if v[3] not in ('NA', '', 'None'):
                        ev.setdefault(v[3], f)
            snap = ev.get('ball_snap')
            act = ev.get('qb_kneel' if kind == 'kneel' else 'pass_forward')
            if snap is None or act is None or 'ball' not in frames[snap]:
                continue
            off = 'home' if p['possessionTeam'] == games[k[0]]['homeTeamAbbr'] else 'away'
            qb = next((x for x, v in frames[snap].items() if x != 'ball' and v[2] == off and pos.get(x) == 'QB'), None)
            if qb is None:
                continue
            los = frames[snap]['ball'][0]
            offs = [v for x, v in frames[snap].items() if x != 'ball' and v[2] == off]
            sx = 1.0 if st.mean(v[0] for v in offs) < los else -1.0
            depth = lambda x: (los - x) * sx
            q0 = frames[snap][qb]
            near = sum(1 for x, v in frames[snap].items() if x not in ('ball', qb) and v[2] == off
                       and math.hypot(v[0] - q0[0], v[1] - q0[1]) <= 3.0)
            rushers = 0
            for x, v in frames[snap].items():
                if x == 'ball' or v[2] == off:
                    continue
                for f in ids:
                    if f < snap or f > snap + 10 or x not in frames[f] or qb not in frames[f]:
                        continue
                    m, c = frames[f][x], frames[f][qb]
                    dx, dy = c[0] - m[0], c[1] - m[1]
                    d = math.hypot(dx, dy) or 1e-6
                    vx, vy = m[4] * math.sin(math.radians(m[5])), m[4] * math.cos(math.radians(m[5]))
                    if (vx * dx + vy * dy) / d > 2.0:
                        rushers += 1
                        break
            qa = frames[act].get(qb)
            if qa is None:
                continue
            nearest = min((math.hypot(v[0] - qa[0], v[1] - qa[1]) for x, v in frames[act].items()
                           if x != 'ball' and v[2] != off), default=None)
            rows[kind].append({'depth0': depth(q0[0]), 'mates': near, 't': (act - snap) / 10.0, 'depthAct': depth(qa[0]),
                               'rushers': rushers, 'nearest': nearest, 'yds': float(p['PlayResult'] or 0),
                               'gun': depth(q0[0]) > 3.0})
    for kind in ('kneel', 'spike'):
        g = rows[kind]
        if not g:
            continue
        print('== %s: %d plays | from the gun %d%%' % (kind, len(g), 100 * sum(1 for r in g if r['gun']) // len(g)))
        print('  QB depth at the snap %s yd | teammates within 3 yd of him %s' % (q([r['depth0'] for r in g]), q([r['mates'] for r in g])))
        print('  snap to the %s %s s | QB depth then %s yd' % (kind, q([r['t'] for r in g]), q([r['depthAct'] for r in g])))
        print('  defenders who rush %s | nearest defender at it %s yd | yards %s' % (
            q([r['rushers'] for r in g]), q([r['nearest'] for r in g]), q([r['yds'] for r in g])))


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 999)
