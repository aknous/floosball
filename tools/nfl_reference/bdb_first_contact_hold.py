"""Does the first man's contact hold (2026-10-11, the head-on defender)? NFL Big Data Bowl 2021, licensed, local reference
only; `tools/viewer/first_contact_hold_sim.py` measures the sim the same way.

For each replay-scorecard moment (`bdb_approach_states.py`) where THE defender (the one the moment is about) got within
CONTACT_YARDS of the carrier: from that first frame to the end of the play, did they come apart -- the two more than
APART_YARDS apart with the play still on (the runner off him: a broken tackle, a bounce, a sidestep after the touch) --
and the yards and seconds after first contact, and whether the play-by-play names him. Prints the split per situation.
Usage: python tools/nfl_reference/bdb_first_contact_hold.py [weeks]"""
import json, os, statistics as st, sys
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from bdb_contact_break import D, CONTACT_YARDS

STATES = '/Users/andrew/Projects/floosball/data/datasets/derived/approach_states.jsonl'
APART_YARDS = 2.0
BLOCKER_YARDS = 1.5   # another offensive player this close to the defender at first contact: a blocker on him


def approachOf(c, d):
    """(course, drive) from the carrier's and the defender's (x, y, vx, vy) just before contact: the angle between their
    courses (0 running the same way, 180 straight at each other) and the defender's own speed along the line into the
    carrier -- the two factors that decide a first contact in the tracking (`bdb_contact_break_factors.py`)."""
    import math
    cs, ds = math.hypot(c[2], c[3]), math.hypot(d[2], d[3])
    course = (math.degrees(math.acos(max(-1.0, min(1.0, (c[2] * d[2] + c[3] * d[3]) / (cs * ds)))))
              if cs > 0.5 and ds > 0.5 else None)
    lx, ly = c[0] - d[0], c[1] - d[1]
    ln = math.hypot(lx, ly) or 1.0
    return course, (d[2] * lx + d[3] * ly) / ln


def summarize(rows, label):
    print(label)
    for kind in ('headon', 'side', 'behind'):
        g = [r for r in rows if r['kind'] == kind]
        if len(g) < 10:
            continue
        apart = [r for r in g if r['apart']]
        held = [r for r in g if not r['apart']]
        print('  %-6s n %4d | came apart %3.0f%% (at %.2f s p50) | yards after first contact p50: held %.1f, came apart %.1f'
              ' | seconds after: held %.2f, apart %.2f'
              % (kind, len(g), 100.0 * len(apart) / len(g), st.median(r['apartAt'] for r in apart) if apart else 0.0,
                 st.median(r['after'] for r in held) if held else 0.0, st.median(r['after'] for r in apart) if apart else 0.0,
                 st.median(r['secs'] for r in held) if held else 0.0, st.median(r['secs'] for r in apart) if apart else 0.0))
        for lo, hi in ((0, 60), (60, 120), (120, 150), (150, 181)):
            h = [r for r in g if r.get('course') is not None and lo <= r['course'] < hi]
            if len(h) >= 10:
                cred = sum(r['how'] in ('tackle, him', 'out, him') for r in h)
                print('      courses %3d-%3d deg apart: n %4d (%3.0f%%) | came apart %3.0f%% | credited %3.0f%% | his speed into'
                      ' him p50 %.1f' % (lo, hi, len(h), 100.0 * len(h) / len(g), 100.0 * sum(r['apart'] for r in h) / len(h),
                                         100.0 * cred / len(h), st.median(r['drive'] for r in h)))
        for lo, hi in ((-9.0, 2.0), (2.0, 4.0), (4.0, 6.0), (6.0, 20.0)):
            h = [r for r in g if r.get('drive') is not None and lo <= r['drive'] < hi]
            if len(h) >= 10:
                cred = sum(r['how'] in ('tackle, him', 'out, him') for r in h)
                print('      his speed into him %4.1f-%4.1f: n %4d | came apart %3.0f%% | credited %3.0f%%'
                      % (max(lo, -9.9), min(hi, 9.9), len(h), 100.0 * sum(r['apart'] for r in h) / len(h), 100.0 * cred / len(h)))
        if any('blocked' in r for r in g):
            for b in (True, False):
                h = [r for r in g if r.get('blocked') is b]
                if len(h) >= 10:
                    cred = sum(r['how'] in ('tackle, him', 'out, him') for r in h)
                    print('      %s: n %4d (%3.0f%%) | came apart %3.0f%% | credited %3.0f%%'
                          % ('a blocker on him' if b else 'no blocker on him', len(h), 100.0 * len(h) / len(g),
                             100.0 * sum(r['apart'] for r in h) / len(h), 100.0 * cred / len(h)))
        for key, label, edges in (('late', 'his turn in the 0.3 s before contact (deg)', (0, 10, 25, 45, 360)),
                                  ('square', 'defender squared up (cos of his chest to the man)', (-1.01, 0.5, 0.8, 0.95, 1.01))):
            cells = []
            for lo, hi in zip(edges, edges[1:]):
                h = [r for r in g if r.get(key) is not None and lo <= r[key] < hi]
                if len(h) >= 10:
                    cred = sum(r['how'] in ('tackle, him', 'out, him') for r in h)
                    cells.append('%s-%s: n %d, apart %.0f%%, credited %.0f%%' % (lo, hi, len(h),
                                 100.0 * sum(r['apart'] for r in h) / len(h), 100.0 * cred / len(h)))
            vals = [r[key] for r in g if r.get(key) is not None]
            if vals:
                print('      %s p50 %.2f | %s' % (label, st.median(vals), ' | '.join(cells)))
        for name, h in (('held', held), ('came apart', apart)):
            if h:
                ends = {}
                for r in h:
                    ends[r['how']] = ends.get(r['how'], 0) + 1
                print('      %-10s %s' % (name, ', '.join('%s %.0f%%' % (k, 100.0 * v / len(h)) for k, v in sorted(ends.items()))))


def howOf(ended, credited):
    if ended == 'tackle':
        return 'tackle, him' if credited else 'tackle, a teammate'
    if ended == 'out_of_bounds':
        return 'out, him' if credited else 'out, not him'
    return ended


def main(weeks):
    want = {}
    for line in open(STATES):
        s = json.loads(line)
        if s.get('kind') in ('headon', 'side', 'behind') and s['week'] in weeks and s['drive'] >= 1.0 and s['contact']:
            want.setdefault((s['gameId'], s['playId']), []).append(s)
    rows = []
    for w in weeks:
        df = pd.read_csv(os.path.join(D, 'week%d.csv' % w),
                         usecols=['x', 'y', 's', 'dir', 'o', 'event', 'nflId', 'frameId', 'gameId', 'playId',
                                  'playDirection', 'team'])
        for (gid, pid), p in df.groupby(['gameId', 'playId'], sort=False):
            if (gid, pid) not in want:
                continue
            ev = p[p['event'].notna()]
            endEv = ev[ev['event'].isin(['tackle', 'out_of_bounds', 'touchdown'])]
            if endEv.empty:
                continue
            end = int(endEv['frameId'].min())
            for s in want[(gid, pid)]:
                car = p[p['nflId'] == s['carrier']].set_index('frameId')
                dfd = p[p['nflId'] == s['defender']].set_index('frameId')
                left = str(car['playDirection'].iloc[0]) == 'left'
                sx = (lambda x: -x) if left else (lambda x: x)
                start = end - int(round(s['seconds'] * 10))
                first, apartAt, closest = None, None, 99.0
                for f in range(start, end + 1):
                    if f not in car.index or f not in dfd.index:
                        continue
                    d = ((car.loc[f]['x'] - dfd.loc[f]['x']) ** 2 + (car.loc[f]['y'] - dfd.loc[f]['y']) ** 2) ** 0.5
                    if first is None:
                        if d <= CONTACT_YARDS:
                            first = f
                    if first is not None and apartAt is None:
                        closest = min(closest, float(d))
                    if first is not None and d > APART_YARDS and f < end:
                        apartAt = f
                        break
                if first is None or end not in car.index:
                    continue
                import math
                k = first - 1 if (first - 1) in car.index and (first - 1) in dfd.index else first
                st4 = lambda r: (float(r['x']), float(r['y']), float(r['s']) * math.sin(math.radians(float(r['dir']))),
                                 float(r['s']) * math.cos(math.radians(float(r['dir']))))
                course, drive = approachOf(st4(car.loc[k]), st4(dfd.loc[k]))
                # a blocker on him: another offensive player within BLOCKER_YARDS of the defender at contact -- the
                # replays have none, the NFL plays do
                mates = p[(p['frameId'] == k) & (p['team'] == car['team'].iloc[0]) & (p['nflId'] != s['carrier'])
                          & p['nflId'].notna()]
                dk = dfd.loc[k]
                blocked = bool(len(mates)) and float((((mates['x'] - dk['x']) ** 2 + (mates['y'] - dk['y']) ** 2)
                                                      ** 0.5).min()) <= BLOCKER_YARDS
                # the runner's late move: his heading change over the 0.3 s before contact
                late = None
                if (first - 3) in car.index and float(car.loc[first - 3]['s']) > 1.0 and float(car.loc[k]['s']) > 1.0:
                    late = abs((float(car.loc[k]['dir']) - float(car.loc[first - 3]['dir']) + 180.0) % 360.0 - 180.0)
                # the defender squared up: his chest (`o`, clockwise from +y like `dir`) against the line to the man
                o = math.radians(float(dfd.loc[k]['o'])) if dfd.loc[k]['o'] == dfd.loc[k]['o'] else None
                square = None
                if o is not None:
                    lx, ly = float(car.loc[k]['x']) - float(dfd.loc[k]['x']), float(car.loc[k]['y']) - float(dfd.loc[k]['y'])
                    ln = math.hypot(lx, ly) or 1.0
                    square = (math.sin(o) * lx + math.cos(o) * ly) / ln
                rows.append(dict(kind=s['kind'], apart=apartAt is not None,
                                 apartAt=(apartAt - first) / 10.0 if apartAt is not None else None,
                                 after=sx(float(car.loc[end]['x'])) - sx(float(car.loc[first]['x'])),
                                 secs=(end - first) / 10.0, how=howOf(s['ended'], s['made']), closest=closest,
                                 course=course, drive=drive, late=late, square=square, blocked=blocked))
    summarize(rows, 'NFL, the moment\'s defender within %.1f yd of the carrier:' % CONTACT_YARDS)
    return rows


if __name__ == '__main__':
    main([int(a) for a in sys.argv[1:]] or list(range(1, 9)))
