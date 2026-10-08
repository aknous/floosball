"""What an end-around and a reverse look like -- NFL (Big Data Bowl 2019, 2017 weeks 1-6, every player tracked, licensed,
local reference only).

Plays the play-by-play calls a reverse or an end around (not 'reversed', which is the replay booth). For each, the man
who ends up with the ball: where he lines up (depth behind the line, width from the ball), how fast he is moving at the
snap (jet motion or standing), when he takes the ball (the first frame the ball is within a yard of him) and where
(depth, and how far across the field from where he started), his speed then; how long until he crosses the line and how
far across the field he has gone by then; and the yards. A second exchange in the description ('first handoff went to',
'from 26-Bell') marks a true reverse.
Usage: python tools/nfl_reference/bdb2019_end_around.py [games]"""
import collections, csv, glob, math, os, re, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2019'


def q(v):
    v = sorted(x for x in v if x is not None)
    if not v:
        return '-'
    return 'p25 %.2f p50 %.2f p75 %.2f (n %d)' % (v[len(v) // 4], v[len(v) // 2], v[3 * len(v) // 4], len(v))


def main(nGames=999):
    pos = {r['nflId']: r['PositionAbbr'] for r in csv.DictReader(open(os.path.join(D, 'players.csv')))}
    games = {r['gameId']: r for r in csv.DictReader(open(os.path.join(D, 'games.csv')))}
    plays = {}
    for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
        d = r['playDescription']
        if re.search(r'\breverse\b|end around', d, re.I) and 'reversed' not in d.lower() and ' pass ' not in d:
            plays[(r['gameId'], r['playId'])] = r
    rows = []
    for path in sorted(glob.glob(os.path.join(D, 'tracking_gameId_*.csv')))[:nGames]:
        fr = collections.defaultdict(lambda: collections.defaultdict(dict))
        for r in csv.DictReader(open(path)):
            k = (r['gameId'], r['playId'])
            if k in plays and r['x'] not in ('NA', ''):
                fr[k][int(r['frame.id'])][r['nflId'] if r['team'] != 'ball' else 'ball'] = (
                    float(r['x']), float(r['y']), r['team'], r['event'], float(r['s']) if r['s'] not in ('NA', '') else 0.0)
        for k, frames in fr.items():
            p = plays[k]
            ids = sorted(frames)
            ev = {}
            for f in ids:
                for v in frames[f].values():
                    if v[3] not in ('NA', '', 'None'):
                        ev.setdefault(v[3], f)
            snap = ev.get('ball_snap')
            if snap is None or 'ball' not in frames[snap]:
                continue
            off = 'home' if p['possessionTeam'] == games[k[0]]['homeTeamAbbr'] else 'away'
            los = frames[snap]['ball'][0]
            by = frames[snap]['ball'][1]
            offs = [v for x, v in frames[snap].items() if x != 'ball' and v[2] == off]
            sx = 1.0 if st.mean(v[0] for v in offs) < los else -1.0
            depth = lambda x: (los - x) * sx
            # the carrier: the offensive player nearest the ball 2.5 s after the snap
            late = min(ids, key=lambda f: abs(f - (snap + 25)))
            if 'ball' not in frames[late]:
                continue
            b = frames[late]['ball']
            car = min((x for x, v in frames[late].items() if x != 'ball' and v[2] == off),
                      key=lambda x: math.hypot(frames[late][x][0] - b[0], frames[late][x][1] - b[1]))
            if car not in frames[snap]:
                continue
            c0 = frames[snap][car]
            # ⚠️ MOTION: where he SET before the snap (the `line_set` event, else the first frame), how long before the
            # snap he started moving (first frame over 1.5 yd/s), and the man across from him when he set -- does that
            # defender travel with him before the snap (man coverage) or stay put (zone)
            setF = ev.get('line_set', ids[0])
            if car in frames[setF]:
                cs = frames[setF][car]
                mov = next((f for f in ids if setF <= f <= snap and car in frames[f] and frames[f][car][4] > 1.5), None)
                motionLead = (snap - mov) / 10.0 if mov is not None else 0.0
                ds = [(x, v) for x, v in frames[setF].items() if x != 'ball' and v[2] != off]
                mate = min(ds, key=lambda xv: math.hypot(xv[1][0] - cs[0], xv[1][1] - cs[1]))[0] if ds else None
                followed = (abs(frames[snap][mate][1] - frames[setF][mate][1]) if mate in frames[snap] else None)
                setWidth, carMoved = abs(cs[1] - by), abs(c0[1] - cs[1])
                towardBall = (abs(c0[1] - by) < abs(cs[1] - by))
            else:
                motionLead = followed = setWidth = carMoved = None
                towardBall = None
            take = None
            for f in ids:
                if f < snap or car not in frames[f] or 'ball' not in frames[f]:
                    continue
                bb = frames[f]['ball']
                if math.hypot(frames[f][car][0] - bb[0], frames[f][car][1] - bb[1]) <= 1.0:
                    take = f
                    break
            if take is None:
                continue
            ct = frames[take][car]
            # his speed every quarter second from the snap to the exchange: does he stand, jog, or build into it
            curve = [frames[f][car][4] if car in frames.get(f, {}) else None
                     for f in range(snap, take + 1, 2)]
            # his path to the exchange: (depth behind the line, yards come across toward the ball) every 0.4 s
            path = [(depth(frames[f][car][0]), abs(c0[1] - by) - abs(frames[f][car][1] - by))
                    for f in range(snap, take + 1, 4) if car in frames.get(f, {})]
            cross = next((f for f in ids if f >= take and car in frames[f] and depth(frames[f][car][0]) <= 0.0), None)
            # a second after the exchange: the nearest defender to him, and the deepest defender in the backfield
            f1 = min(ids, key=lambda f: abs(f - (take + 10)))
            near1 = deep1 = None
            if car in frames[f1]:
                cx, cy = frames[f1][car][:2]
                ds = [v for x, v in frames[f1].items() if x != 'ball' and v[2] != off]
                if ds:
                    n = min(ds, key=lambda v: math.hypot(v[0] - cx, v[1] - cy))
                    near1 = (math.hypot(n[0] - cx, n[1] - cy), -depth(n[0]))
                    deep1 = max(depth(v[0]) for v in ds)
            rows.append({'near1': near1[0] if near1 else None, 'near1Depth': near1[1] if near1 else None,
                         'deep1': deep1, 'carDepth1': depth(frames[f1][car][0]) if car in frames[f1] else None,
                         'curve': curve, 'path': path, 'motionLead': motionLead, 'followed': followed, 'setWidth': setWidth, 'carMoved': carMoved,
                         'towardBall': towardBall,
                         'pos': pos.get(car, '?'), 'depth0': depth(c0[0]), 'width0': abs(c0[1] - by), 'speed0': c0[4],
                         'tTake': (take - snap) / 10.0, 'depthTake': depth(ct[0]), 'acrossTake': abs(ct[1] - c0[1]),
                         'speedTake': ct[4],
                         'tCross': (cross - take) / 10.0 if cross else None,
                         'acrossCross': abs(frames[cross][car][1] - c0[1]) if cross else None,
                         'yds': float(p['PlayResult'] or 0),
                         'double': bool(re.search(r'first handoff|from \d+-|reverse .* to .* to', p['playDescription'], re.I))})
    print('== his path to the exchange, every 0.4 s: (depth behind the line, yards come across toward the ball)')
    for r in sorted(rows, key=lambda r: (r['double'], r['speed0'] > 3.0)):
        print('  %-8s %s' % ('reverse' if r['double'] else 'motion' if r['speed0'] > 3.0 else 'set',
                             ' '.join('(%.1f,%.1f)' % p for p in r['path'])))
    print('== his speed from the snap to the exchange, every 0.2 s (yd/s)')
    for r in sorted(rows, key=lambda r: (r['double'], r['speed0'] > 3.0)):
        print('  %-8s %s | exchange at %.1f s' % ('reverse' if r['double'] else 'motion' if r['speed0'] > 3.0 else 'set',
                                                ' '.join('%.1f' % v if v is not None else ' - ' for v in r['curve']), r['tTake']))
    for r in rows:
        if r['double']:
            print('== a true reverse: set %.1f wide %.1f deep, %.1f yd/s at the snap | second exchange at %.2f s, %.1f deep, '
                  'having come %.1f across, %.1f yd/s | crosses the line %.1f s later | %+.0f yards' % (
                      r['width0'], r['depth0'], r['speed0'], r['tTake'], r['depthTake'], r['acrossTake'],
                      r['speedTake'], r['tCross'] or -1, r['yds']))
    groups = (('all', rows), ('in motion at the snap (over 3 yd/s)', [r for r in rows if r['speed0'] > 3.0]),
              ('set at the snap', [r for r in rows if r['speed0'] <= 3.0]))
    for name, g in groups[1:]:
        if not g:
            continue
        print('== %s: %d plays | moving toward the ball %d' % (name, len(g), sum(1 for r in g if r['towardBall'])))
        for key, label in (('setWidth', 'width from the ball when he set (yd)'), ('motionLead', 'motion started before the snap (s)'),
                           ('carMoved', 'across the field he moved before the snap (yd)'), ('width0', 'width at the snap (yd)'),
                           ('depth0', 'depth at the snap (yd)'), ('speed0', 'speed at the snap (yd/s)'),
                           ('followed', 'the man across from him, how far he moved with him (yd)'),
                           ('tTake', 'snap to the exchange (s)'), ('depthTake', 'depth at the exchange (yd)'),
                           ('speedTake', 'speed at the exchange (yd/s)'), ('yds', 'yards')):
            print('  %-55s %s' % (label, q([r[key] for r in g])))
    print('== end arounds / reverses: %d | positions %s | true reverses (two exchanges) %d' % (
        len(rows), dict(collections.Counter(r['pos'] for r in rows)), sum(r['double'] for r in rows)))
    for key, label in (('depth0', 'depth at the snap (yd)'), ('width0', 'width from the ball at the snap (yd)'),
                       ('speed0', 'speed at the snap (yd/s)'), ('tTake', 'snap to the exchange (s)'),
                       ('depthTake', 'depth at the exchange (yd)'),
                       ('acrossTake', 'across the field from his start to the exchange (yd)'),
                       ('speedTake', 'speed at the exchange (yd/s)'), ('tCross', 'exchange to crossing the line (s)'),
                       ('acrossCross', 'across the field from his start when he crosses (yd)'), ('yds', 'yards'),
                       ('carDepth1', 'a second after the exchange: his depth (yd)'),
                       ('near1', '  ...the nearest defender to him (yd)'),
                       ('near1Depth', '  ...that defender, yards past the line (- = in the backfield)'),
                       ('deep1', '  ...the deepest defender in the backfield (yd behind the line)')):
        print('  %-55s %s' % (label, q([r[key] for r in rows])))


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 999)
