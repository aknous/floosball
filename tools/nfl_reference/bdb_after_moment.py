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
                             usecols=['x', 'y', 's', 'dir', 'event', 'nflId', 'frameId', 'gameId', 'playId', 'team', 'position',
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
                    first, curve, down, hit = None, None, None, None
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
                            # downfield part of his velocity at the same marks (tracking `dir` is clockwise from +y)
                            down = [float(car.loc[f + k]['s']) * math.sin(math.radians(float(car.loc[f + k]['dir'])))
                                    * (-1.0 if left else 1.0) if (f + k <= end and f + k in car.index) else None
                                    for k in (0, 3, 5, 10)]
                            # the hit: where the nearest man was off the carrier's heading (0 in front, 90 beside, 180
                            # behind), the carrier's downfield speed a fifth of a second before, and how fast the
                            # two were closing along the line between them
                            hit = None
                            k0 = f - 2 if (f - 2) in car.index else f
                            p0 = car.loc[k0]
                            hv = (float(p0['s']) * math.sin(math.radians(float(p0['dir']))),
                                  float(p0['s']) * math.cos(math.radians(float(p0['dir']))))
                            dd = (((m['x'] - c['x']) ** 2 + (m['y'] - c['y']) ** 2) ** 0.5)
                            n = m.loc[dd.idxmin()]
                            lx, ly = float(n['x']) - float(c['x']), float(n['y']) - float(c['y'])
                            ln, hn = math.hypot(lx, ly), math.hypot(*hv)
                            if ln > 1e-6 and hn > 0.5:
                                cosb = (lx * hv[0] + ly * hv[1]) / (ln * hn)
                                # closing speed with both men a fifth of a second before contact, before the hit
                                # itself has slowed either of them, and at contact for comparison
                                nd = dfn[(dfn['nflId'] == n['nflId']) & (dfn['frameId'] == k0)]
                                n0 = nd.iloc[0] if len(nd) else n
                                closing = []
                                for dm, cm in ((n0, p0), (n, c)):
                                    dv = (float(dm['s']) * math.sin(math.radians(float(dm['dir']))),
                                          float(dm['s']) * math.cos(math.radians(float(dm['dir']))))
                                    cv = (float(cm['s']) * math.sin(math.radians(float(cm['dir']))),
                                          float(cm['s']) * math.cos(math.radians(float(cm['dir']))))
                                    ux, uy = float(cm['x']) - float(dm['x']), float(cm['y']) - float(dm['y'])
                                    un = math.hypot(ux, uy) or 1.0
                                    closing.append(((dv[0] - cv[0]) * ux + (dv[1] - cv[1]) * uy) / un)
                                hit = dict(bearing=math.degrees(math.acos(max(-1.0, min(1.0, cosb)))),
                                           pre=hv[0] * (-1.0 if left else 1.0), closing=closing[1],
                                           closingBefore=closing[0], tacklerSpeedBefore=float(n0['s']))
                            break
                    if x0 is None:
                        continue
                    xe = sx(float(car.loc[end]['x'])) if end in car.index else None
                    fh.write(json.dumps(dict(kind=s['kind'], gameId=int(gid), playId=int(pid), total=(xe - x0) if xe is not None else None,
                                             seconds=s['seconds'], first=first, curve=curve, down=down, hit=hit, ended=s['ended'])) + '\n')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], [int(a) for a in sys.argv[3:]] or list(range(1, 9)))
