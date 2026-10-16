"""How each role starts a passing play -- NFL Big Data Bowl tracking (licensed, local reference only).

Every time is measured from the BALL MOVING, not the recorded snap event: the event runs ~0.1-0.15 s ahead of the ball
(BDB 2023 week 1: the ball has moved a median 0.21 yd 0.1 s after the event, 1.17 yd at 0.2 s). The ball's first move
is the first frame it is 0.15 yd from where it sat three frames before the event.

  * FIRST MOVE: when he is first 0.25 yd from where he stood as the ball moved;
  * SPEED (tracking `s`, yd/s) at each moment after the ball moved -- the acceleration ramp.

  2023 (traditional dropbacks, no play action) -- the line and the rush, which 2021 does not track:
      offensive line (PFF LT LG C RG RT in 'Pass Block'), edge rushers, inside rushers, receivers, coverage.
  2021 -- receivers by ROUTE (the tracking's own `route` column), and the defensive backs.

Usage: python tools/nfl_reference/bdb_start.py 2023 [weeks] | 2021 [weeks]
"""
import collections, csv, glob, math, os, re, statistics as st, sys

ROOT = '/Users/andrew/Projects/floosball/data/datasets'
TIMES = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0, 1.2, 1.5)
MOVED = 0.25
BALL_MOVED = 0.15


def q(v, ps=(25, 50, 75)):
    v = sorted(x for x in v if x is not None)
    if not v:
        return '-'
    return ' '.join('p%d %.2f' % (p, v[min(len(v) - 1, int(len(v) * p / 100))]) for p in ps)


def ballMoves(ball, snap):
    """The frame the ball first moves, or None. `ball` is {frame: (x, y)}."""
    base = ball.get(snap - 3) or ball.get(snap - 2) or ball.get(snap - 1) or ball.get(snap)
    if base is None:
        return None
    for f in range(snap - 2, snap + 6):
        p = ball.get(f)
        if p is not None and math.hypot(p[0] - base[0], p[1] - base[1]) >= BALL_MOVED:
            return f
    return None


def startOf(track, f0):
    """track: {frame: (x, y, s)}. From frame f0 (the ball moving): first-move time and speed at each moment."""
    if f0 not in track:
        return None
    x0, y0, _s = track[f0]
    row = {'first': None, 'speed': {}}
    for f in sorted(track):
        if f < f0:
            continue
        t = (f - f0) / 10.0
        x, y, s = track[f]
        if row['first'] is None and math.hypot(x - x0, y - y0) >= MOVED:
            row['first'] = t
        for T in TIMES:
            if abs(t - T) < 0.051:
                row['speed'][T] = s
    return row


def report(groups, order=None):
    for name in (order or sorted(groups)):
        g = groups.get(name, [])
        if len(g) < 30:
            continue
        def pct(v, p):
            v = sorted(v)
            return v[min(len(v) - 1, int(len(v) * p / 100))]
        cells = '  '.join('%.1f %.2f' % (T, st.median([r['speed'][T] for r in g if T in r['speed']]))
                          for T in TIMES if sum(1 for r in g if T in r['speed']) >= 30)
        hi = '  '.join('%.1f %.2f' % (T, pct([r['speed'][T] for r in g if T in r['speed']], 90))
                       for T in TIMES if sum(1 for r in g if T in r['speed']) >= 30)
        print('  %-22s n %6d | first move %s s' % (name, len(g), q([r['first'] for r in g])))
        print('  %-22s speed  %s' % ('', cells))
        print('  %-22s p90    %s' % ('', hi))


def _weeks(d, n):
    return sorted(glob.glob(os.path.join(d, 'week*.csv')), key=lambda p: int(re.findall(r'\d+', os.path.basename(p))[0]))[:n]


def run2023(weeks=2):
    D = os.path.join(ROOT, 'nfl-big-data-bowl-2023')
    plays = {(r['gameId'], r['playId']) for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['dropBackType'] == 'TRADITIONAL' and r['pff_playAction'] == '0'}
    role, lined = collections.defaultdict(dict), collections.defaultdict(dict)
    for r in csv.DictReader(open(os.path.join(D, 'pffScoutingData.csv'))):
        k = (r['gameId'], r['playId'])
        role[k][r['nflId']] = r['pff_role']
        lined[k][r['nflId']] = r['pff_positionLinedUp']
    groups = collections.defaultdict(list)
    lag = []
    for w in _weeks(D, weeks):
        cur, rows = None, []

        def flush(k, rows):
            if k is None or k not in plays:
                return
            snap = next((int(r['frameId']) for r in rows if r['event'] in ('ball_snap', 'autoevent_ballsnap')), None)
            if snap is None:
                return
            ball = {int(r['frameId']): (float(r['x']), float(r['y'])) for r in rows if r['team'] == 'football'}
            f0 = ballMoves(ball, snap)
            if f0 is None:
                return
            lag.append((f0 - snap) / 10.0)
            by = ball[snap][1] if snap in ball else None
            tracks = collections.defaultdict(dict)
            for r in rows:
                if r['nflId'] not in ('NA', ''):
                    tracks[r['nflId']][int(r['frameId'])] = (float(r['x']), float(r['y']), float(r['s']))
            rl, ln = role.get(k, {}), lined.get(k, {})
            tw = [abs(tracks[n][snap][1] - by) for n, p in ln.items() if p in ('LT', 'RT') and n in tracks and snap in tracks[n]]
            box = (max(tw) + 0.5) if tw and by is not None else None
            for n, tr in tracks.items():
                r_, p = rl.get(n), ln.get(n, '')
                if r_ == 'Pass Block' and p in ('LT', 'LG', 'C', 'RG', 'RT'):
                    g = 'offensive line'
                elif r_ == 'Pass Rush' and box is not None and snap in tr:
                    g = 'edge rusher' if abs(tr[snap][1] - by) > box else 'inside rusher'
                elif r_ == 'Pass Route' and p[:2] in ('LW', 'RW', 'SL', 'SR'):
                    g = 'receiver'
                elif r_ == 'Pass Route' and p.startswith('TE'):
                    g = 'tight end (route)'
                elif r_ == 'Pass Route' and p.startswith('HB'):
                    g = 'back (route)'
                elif r_ == 'Coverage':
                    g = 'coverage'
                else:
                    continue
                s = startOf(tr, f0)
                if s:
                    groups[g].append(s)

        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            if k != cur:
                flush(cur, rows)
                cur, rows = k, []
            rows.append(r)
        flush(cur, rows)
    print('== NFL 2023 by role, from the ball moving (the ball moved %s s after the recorded snap)' % q(lag))
    report(groups, ('offensive line', 'inside rusher', 'edge rusher', 'receiver', 'tight end (route)',
                    'back (route)', 'coverage'))


def run2023Passer(weeks=8):
    """The passer himself (PFF role 'Pass'), from the ball moving, by how he dropped: traditional against a designed
    rollout (play-action or not), and in the gun (2+ yd behind the ball at the snap) against under centre. Owner,
    2026-10-16: the sprint-out passer was held to a drop's start curve and rolled 0.8 yd in a second."""
    D = os.path.join(ROOT, 'nfl-big-data-bowl-2023')
    kind = {}
    for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
        db = r['dropBackType'] or ''
        kind[(r['gameId'], r['playId'])] = ('rollout' if db.startswith('DESIGNED_ROLLOUT') else
                                            'traditional' if db == 'TRADITIONAL' else None)
    passer = {}
    for r in csv.DictReader(open(os.path.join(D, 'pffScoutingData.csv'))):
        if r['pff_role'] == 'Pass':
            passer[(r['gameId'], r['playId'])] = r['nflId']
    groups = collections.defaultdict(list)
    for w in _weeks(D, weeks):
        cur, rows = None, []

        def flush(k, rows):
            if k is None or not kind.get(k) or k not in passer:
                return
            snap = next((int(r['frameId']) for r in rows if r['event'] in ('ball_snap', 'autoevent_ballsnap')), None)
            if snap is None:
                return
            ball = {int(r['frameId']): (float(r['x']), float(r['y'])) for r in rows if r['team'] == 'football'}
            f0 = ballMoves(ball, snap)
            if f0 is None or snap not in ball:
                return
            tr = {int(r['frameId']): (float(r['x']), float(r['y']), float(r['s'])) for r in rows if r['nflId'] == passer[k]}
            if snap not in tr:
                return
            gun = abs(tr[snap][0] - ball[snap][0]) > 2.0
            s = startOf(tr, f0)
            if s:
                groups['%s, %s' % (kind[k], 'gun' if gun else 'under centre')].append(s)

        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            if k != cur:
                flush(cur, rows)
                cur, rows = k, []
            rows.append(r)
        flush(cur, rows)
    print('== NFL 2023 passers, from the ball moving: traditional dropbacks against designed rollouts')
    report(groups, ('traditional, gun', 'traditional, under centre', 'rollout, gun', 'rollout, under centre'))


def run2021(weeks=2):
    D = os.path.join(ROOT, 'nfl-big-data-bowl-2021')
    groups = collections.defaultdict(list)
    lag = []
    for w in _weeks(D, weeks):
        cur, rows = None, []

        def flush(k, rows):
            if k is None:
                return
            snap = next((int(r['frameId']) for r in rows if r['event'] == 'ball_snap'), None)
            if snap is None:
                return
            ball = {int(r['frameId']): (float(r['x']), float(r['y'])) for r in rows if r['displayName'] == 'Football'}
            f0 = ballMoves(ball, snap)
            if f0 is None:
                return
            lag.append((f0 - snap) / 10.0)
            tracks, what = collections.defaultdict(dict), {}
            for r in rows:
                if r['displayName'] == 'Football' or r['nflId'] in ('NA', ''):
                    continue
                tracks[r['nflId']][int(r['frameId'])] = (float(r['x']), float(r['y']), float(r['s']))
                pos, route = r['position'], r.get('route', '')
                if route not in ('', 'NA'):
                    what[r['nflId']] = ('route ' + route) if pos in ('WR', 'TE') else ('back route ' + route)
                elif pos in ('CB',):
                    what[r['nflId']] = 'corner'
                elif pos in ('FS', 'SS', 'S'):
                    what[r['nflId']] = 'safety'
            for n, g in what.items():
                s = startOf(tracks[n], f0)
                if s:
                    groups[g].append(s)

        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            if k != cur:
                flush(cur, rows)
                cur, rows = k, []
            rows.append(r)
        flush(cur, rows)
    print('== NFL 2021 by route, from the ball moving (the ball moved %s s after the recorded snap)' % q(lag))
    order = sorted(groups, key=lambda g: (not g.startswith('route'), g))
    report(groups, order)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a and a[0] == 'passer':
        run2023Passer(int(a[1]) if len(a) > 1 else 8)
        sys.exit(0)
    which = a[0] if a else '2023'
    n = int(a[1]) if len(a) > 1 else 2
    (run2021 if which == '2021' else run2023)(n)
