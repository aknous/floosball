"""NFL Big Data Bowl 2023: how real quarterbacks scramble, measured at the tuck (the 'run' event).

Reference only -- the data is licensed for the competition and lives outside version control, in the
main checkout's data/datasets/ (excluded locally). Tracking stops ~0.6s after the tuck, so this sees
the decision and the first steps, not the run to the whistle.

Coordinates are normalised so the offense moves toward +x, depth is from the line of scrimmage and
width from where the ball was snapped. Compare against `sim_tuck.py`, which measures the sim the same
way. Usage: python tools/nfl_reference/bdb_scramble.py [weeks]"""
import csv, collections, math, statistics as st, sys, glob, os
D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2023'
plays = {}
for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
    if r['passResult'] == 'R':
        plays[(r['gameId'], r['playId'])] = r
roles = {}
for r in csv.DictReader(open(os.path.join(D, 'pffScoutingData.csv'))):
    if (r['gameId'], r['playId']) in plays:
        roles[(r['gameId'], r['playId'], r['nflId'])] = r['pff_role']

frames = collections.defaultdict(lambda: collections.defaultdict(list))   # play -> frameId -> rows
weeks = sorted(glob.glob(os.path.join(D, 'week*.csv')))[:int(sys.argv[1]) if len(sys.argv) > 1 else 8]
for w in weeks:
    for r in csv.DictReader(open(w)):
        k = (r['gameId'], r['playId'])
        if k in plays:
            frames[k][int(r['frameId'])].append(r)

def norm(r, los, by=26.65):
    x, y = float(r['x']), float(r['y'])
    if r['playDirection'] == 'left':
        x, y, los, by = 120.0 - x, 53.3 - y, 120.0 - los, 53.3 - by
        vdir = (float(r['dir']) + 180.0) % 360.0 if r['dir'] not in ('NA', '') else 0.0
    else:
        vdir = float(r['dir']) if r['dir'] not in ('NA', '') else 0.0
    s = float(r['s'])
    # NFL 'dir': 0 = +y (toward the home sideline), 90 = +x. Heading as (vx, vy) in the normalised frame.
    th = math.radians(vdir)
    vx, vy = s * math.sin(th), s * math.cos(th)
    return x - los, y - by, vx, vy, s

out = []
for k, fr in frames.items():
    p = plays[k]
    los = float(p['absoluteYardlineNumber'])
    ids = sorted(fr)
    evs = {f: next((r['event'] for r in fr[f] if r['event'] not in ('None', '')), None) for f in ids}
    snap = next((f for f in ids if evs[f] in ('ball_snap', 'autoevent_ballsnap')), ids[0])
    ball = next((r for r in fr[snap] if r['team'] == 'football'), None)
    by = float(ball['y']) if ball else 26.65
    tuck = next((f for f in ids if evs[f] == 'run'), None)
    if tuck is None:
        continue
    qb = None
    for r in fr[tuck]:
        if roles.get((k[0], k[1], r['nflId'])) == 'Pass':
            qb = r['nflId']
    if qb is None:
        continue
    def qbAt(f):
        for r in fr[f]:
            if r['nflId'] == qb:
                return norm(r, los, by)
        return None
    def defs(f):
        # defenders: team is not the possession team and not football
        o = []
        for r in fr[f]:
            if r['team'] not in (p['possessionTeam'], 'football') and r['nflId'] != 'NA':
                o.append(norm(r, los, by))
        return o
    q = qbAt(tuck)
    after = [f for f in ids if f >= tuck]
    last = qbAt(after[-1])
    # daylight in front at the tuck: nearest defender inside a 45-degree cone upfield
    day = 99.0
    for dx, dy, *_ in defs(tuck):
        rx, ry = dx - q[0], dy - q[1]
        n = math.hypot(rx, ry)
        if n > 1e-6 and rx / n >= 0.7:
            day = min(day, n)
    # heading 1.0s after the tuck (10 frames), relative to upfield
    f1 = next((f for f in after if f >= tuck + 10), after[-1])
    q1 = qbAt(f1)
    out.append({'t': (tuck - snap) / 10.0, 'depth': q[0], 'width': abs(q[1]), 'speed': q[4],
                'vx': q[2], 'vyOut': q[3] * (1 if q[1] >= 0 else -1),
                'day': day, 'framesAfter': len(after),
                'hd1': (math.degrees(math.atan2(abs(q1[3]) * (1 if (q1[3] * q[1]) >= 0 else -1), q1[2])) if q1 else None),
                'gainAtEnd': last[0] if last else None, 'yards': float(p['playResult'])})

def q(v, ps=(10, 25, 50, 75, 90)):
    v = sorted(x for x in v if x is not None)
    return ' '.join('p%d %.1f' % (pp, v[min(len(v) - 1, int(len(v) * pp / 100))]) for pp in ps)

print('scrambles with a tuck frame:', len(out))
print('frames of tracking after the tuck:', q([o['framesAfter'] for o in out]))
print('time of tuck after snap (s):', q([o['t'] for o in out]))
print('QB depth at tuck (yds from LOS, - = behind):', q([o['depth'] for o in out]))
print('QB width at tuck (|y| from the snap):', q([o['width'] for o in out]))
print('QB speed at tuck (yd/s):', q([o['speed'] for o in out]))
print('  upfield component:', q([o['vx'] for o in out]), ' outward component:', q([o['vyOut'] for o in out]))
print('daylight in front at tuck (yds, 45-deg cone):', q([o['day'] for o in out]))
print('heading 1s after tuck (deg; 0 upfield, + toward his own sideline):', q([o['hd1'] for o in out]))
print('play result (yds):', q([o['yards'] for o in out]), ' mean %.2f' % st.mean(o['yards'] for o in out))

# ── split: tucked inside the tackles (a step-up) against outside them (a rollout) ────────────────
TACKLE_BOX = 4.3        # the tackles' outside shoulders, yards from the snap (the sim's `_outsideTheBox`)
for name, grp in (('inside the tackles', [o for o in out if o['width'] < TACKLE_BOX]),
                  ('outside the tackles', [o for o in out if o['width'] >= TACKLE_BOX])):
    print('%s: %d (%.0f%%)' % (name, len(grp), 100.0 * len(grp) / len(out)))
    for key, label in (('t', 'time'), ('depth', 'depth'), ('speed', 'speed'), ('vx', 'upfield'),
                       ('day', 'daylight'), ('hd1', 'heading'), ('yards', 'yards')):
        print('   %-9s %s' % (label, q([o[key] for o in grp])))
