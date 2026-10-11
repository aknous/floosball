"""After a replay-scorecard moment (`bdb_approach_states.py`), how the yards came: before ANY defender first reached the
carrier (within CONTACT_YARDS) and after, and the seconds each took -- the NFL side of splitting the scorecard's "yards
after the moment" (2026-10-11). NFL Big Data Bowl 2021, licensed, local reference only.

Reads the states file and goes back to the tracking for each play. Writes one JSON line per state with the split.
⚠️ NFL DATA: the output goes under `data/datasets/` and is never committed.
Usage: python tools/nfl_reference/bdb_after_moment.py STATES OUT [weeks]"""
import json, math, os, sys
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from bdb_contact_break import D, CONTACT_YARDS
from bdb_headon_cut import HALF_WIDTH


def main(states, out, weeks):
    want = {}
    for line in open(states):
        s = json.loads(line)
        if s.get('kind') in ('headon', 'side', 'behind') and s['week'] in weeks:
            want.setdefault((s['gameId'], s['playId']), []).append(s)
    with open(out, 'w') as fh:
        for w in weeks:
            df = pd.read_csv(os.path.join(D, 'week%d.csv' % w),
                             usecols=['x', 'y', 's', 'event', 'nflId', 'frameId', 'gameId', 'playId', 'team', 'position',
                                      'playDirection'])
            for (gid, pid), p in df.groupby(['gameId', 'playId'], sort=False):
                if (gid, pid) not in want:
                    continue
                ev = p[p['event'].notna()]
                endEv = ev[ev['event'].isin(['tackle', 'out_of_bounds', 'touchdown'])]
                if endEv.empty:
                    continue
                end = int(endEv['frameId'].min())
                ppl = p[p['nflId'].notna()]
                for s in want[(gid, pid)]:
                    car = ppl[ppl['nflId'] == s['carrier']].set_index('frameId')
                    offTeam = car['team'].iloc[0]
                    dfn = ppl[ppl['team'] != offTeam]
                    left = str(car['playDirection'].iloc[0]) == 'left'
                    start = end - int(round(s['seconds'] * 10))
                    sx = (lambda x: 110.0 - x) if left else (lambda x: x - 10.0)
                    x0 = sx(float(car.loc[start]['x'])) if start in car.index else None
                    first, curve = None, None
                    for f in range(start, end + 1):
                        if f not in car.index:
                            continue
                        c = car.loc[f]
                        m = dfn[dfn['frameId'] == f]
                        if len(m) and float((((m['x'] - c['x']) ** 2 + (m['y'] - c['y']) ** 2) ** 0.5).min()) <= CONTACT_YARDS:
                            first = (f - start) / 10.0, sx(float(c['x'])) - x0
                            # the carrier's speed at first contact and after it (None once the play is over)
                            curve = [float(car.loc[f + k]['s']) if (f + k <= end and f + k in car.index) else None
                                     for k in (0, 3, 5, 10)]
                            break
                    if x0 is None:
                        continue
                    xe = sx(float(car.loc[end]['x'])) if end in car.index else None
                    fh.write(json.dumps(dict(kind=s['kind'], gameId=int(gid), playId=int(pid), total=(xe - x0) if xe is not None else None,
                                             seconds=s['seconds'], first=first, curve=curve, ended=s['ended'])) + '\n')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], [int(a) for a in sys.argv[3:]] or list(range(1, 9)))
