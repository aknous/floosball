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
                         usecols=['x', 'y', 'event', 'nflId', 'frameId', 'gameId', 'playId', 'playDirection'])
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
                rows.append(dict(kind=s['kind'], apart=apartAt is not None,
                                 apartAt=(apartAt - first) / 10.0 if apartAt is not None else None,
                                 after=sx(float(car.loc[end]['x'])) - sx(float(car.loc[first]['x'])),
                                 secs=(end - first) / 10.0, how=howOf(s['ended'], s['made']), closest=closest))
    summarize(rows, 'NFL, the moment\'s defender within %.1f yd of the carrier:' % CONTACT_YARDS)
    return rows


if __name__ == '__main__':
    main([int(a) for a in sys.argv[1:]] or list(range(1, 9)))
